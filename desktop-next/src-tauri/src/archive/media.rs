use super::{ArchiveEntry, ArchiveIssue, BroadcastEpisode, Episode, EpisodeCoverage, episode_coverage, inventory};
use crate::{
    file_safety::ExistingPathError,
    naming::{MetadataError, NamingKind, episode_number, filename_metadata},
};
use regex::Regex;
use serde::Deserialize;
use serde_json::Value;
use std::{
    collections::{BTreeSet, HashMap},
    path::Path,
    sync::{LazyLock, atomic::{AtomicBool, Ordering}},
};

#[derive(Deserialize)]
struct CasefoldData {
    folds: HashMap<char, String>,
}

// Unicode 15.0 full folds that differ from lowercase, from the legacy Python
// runtime. The usual one-character lowercase mappings are supplied by Rust.
static CASEFOLD: LazyLock<CasefoldData> = LazyLock::new(|| {
    serde_json::from_str(include_str!("casefold_delta.json")).expect("valid casefold data")
});
static NON_GROUP_CHAR: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"[^\p{L}\p{N}_]").unwrap());

fn group_name(title: &str) -> String {
    let mut name = String::with_capacity(title.len());
    for ch in title.chars() {
        if let Some(replacement) = CASEFOLD.folds.get(&ch) {
            name.push_str(replacement);
        } else {
            name.extend(ch.to_lowercase());
        }
    }
    NON_GROUP_CHAR.replace_all(&name, "").into_owned()
}

#[derive(Debug)]
pub struct MediaGroup {
    pub key: String,
    pub series: bool,
    pub title: String,
    pub year: String,
    pub files: usize,
    pub size: u128,
    pub episodes: BTreeSet<Episode>,
    pub sample_release: String,
}

impl MediaGroup {
    /// Reads a Python archive cache entry for this exact normalized group key.
    pub fn cached_coverage(&self, records: &serde_json::Map<String, Value>, today: &str) -> Option<EpisodeCoverage> {
        let entry = records.get(&self.key)?;
        let show = entry.get("tvmaze")?;
        if let Some(selected) = entry["selected_show_id"].as_u64()
            && show["show_id"].as_u64() != Some(selected)
        {
            return None;
        }
        self.coverage(show, today)
    }

    pub fn coverage(&self, tvmaze: &Value, today: &str) -> Option<EpisodeCoverage> {
        if !self.series || tvmaze["match_status"] != "Eşleşti" {
            return None;
        }
        let aired: Vec<_> = tvmaze["episodes"].as_array()?.iter()
            .filter_map(|item| Some(BroadcastEpisode {
                episode: Episode {
                    season: u16::try_from(item["season"].as_u64()?).ok()?,
                    number: u16::try_from(item["number"].as_u64()?).ok()?,
                },
                airdate: item["airdate"].as_str()?.to_owned(),
            })).collect();
        Some(episode_coverage(self.episodes.iter().copied(), &aired, today))
    }
}

#[derive(Debug, Default)]
pub struct MediaInventory {
    pub groups: Vec<MediaGroup>,
    pub video_count: usize,
    pub issues: Vec<ArchiveIssue>,
    pub metadata_issues: Vec<(String, MetadataError)>,
    pub cancelled: bool,
}

pub(crate) fn find_series<'a>(
    inventory: &'a MediaInventory,
    title: &str,
    year: &str,
) -> Option<&'a MediaGroup> {
    if inventory.cancelled || !inventory.issues.is_empty() || !inventory.metadata_issues.is_empty() {
        return None;
    }
    let title = group_name(title);
    let mut matches = inventory.groups.iter().filter(|group| {
        group.series && (year.is_empty() || group.year == year) && group_name(&group.title) == title
    });
    let group = matches.next()?;
    matches.next().is_none().then_some(group)
}

/// Groups local media without probing files or calling providers.
pub fn media_inventory(root: &Path, cancel: &AtomicBool) -> Result<MediaInventory, ExistingPathError> {
    let entries = inventory(root, cancel)?;
    let mut result = group_entries(&entries.entries, cancel);
    result.issues = entries.issues;
    result.cancelled |= entries.cancelled;
    Ok(result)
}

pub(crate) fn group_entries(entries: &[ArchiveEntry], cancel: &AtomicBool) -> MediaInventory {
    let mut result = MediaInventory::default();
    let mut index = HashMap::new();
    for entry in entries {
        if cancel.load(Ordering::Relaxed) {
            result.cancelled = true;
            break;
        }
        let file = Path::new(&entry.relative);
        let Some(extension) = file.extension().and_then(|value| value.to_str()) else {
            continue;
        };
        if !matches!(extension.to_ascii_lowercase().as_str(),
            "mkv" | "mp4" | "avi" | "m4v" | "ts" | "wmv" | "mov" | "webm")
        {
            continue;
        }
        result.video_count += 1;
        let parsed = filename_metadata(file, NamingKind::Dizi).and_then(|series| {
            if series["number"].is_empty() {
                filename_metadata(file, NamingKind::Film).map(|film| (false, film))
            } else {
                Ok((true, series))
            }
        });
        let (series, data) = match parsed {
            Ok(item) => item,
            Err(error) => {
                result.metadata_issues.push((entry.relative.clone(), error));
                continue;
            }
        };
        let title = if data["title"].is_empty() {
            file.file_stem().and_then(|name| name.to_str()).unwrap_or_default()
        } else {
            &data["title"]
        };
        let year = &data["year"];
        let kind = if series { "Dizi" } else { "Film" };
        let key = format!("{kind}|{}|{year}", group_name(title));
        let position = *index.entry(key.clone()).or_insert_with(|| {
            let position = result.groups.len();
            result.groups.push(MediaGroup {
                key, series, title: title.to_owned(), year: year.clone(), files: 0, size: 0,
                episodes: BTreeSet::new(),
                sample_release: file.file_name().and_then(|name| name.to_str())
                    .unwrap_or_default().to_owned(),
            });
            position
        });
        let group = &mut result.groups[position];
        group.files += 1;
        group.size += u128::from(entry.size);
        if series {
            let season = episode_number(&data["season"], 99).expect("parsed season");
            let first = episode_number(&data["number"], 999).expect("parsed episode");
            let last = episode_number(&data["number_last"], 999).unwrap_or(first);
            group.episodes.extend((first..=last).map(|number| Episode { season, number }));
        }
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;
    use serde_json::json;
    use std::fs;

    fn fixture() -> TestDirectory {
        let root = TestDirectory::new();
        fs::create_dir(root.0.join("season")).unwrap();
        for file in [
            "Straße.S01E01-E02.mkv",
            "season/STRASSE.S01E04.MP4",
            "Ayrı.Film.2025.1080p.mkv",
            "Hatalı.S01E02E04.mkv",
            "atla.srt",
        ] {
            fs::write(root.0.join(file), b"test").unwrap();
        }
        root
    }

    #[test]
    fn combines_ranges_and_compares_aired_episodes() {
        let root = fixture();
        let result = media_inventory(&root.0, &AtomicBool::new(false)).unwrap();
        assert_eq!(result.video_count, 4);
        assert_eq!(result.metadata_issues.len(), 1);
        let series = result.groups.iter().find(|group| group.series).unwrap();
        assert_eq!(series.key, "Dizi|strasse|");
        assert_eq!(series.files, 2);
        assert_eq!(series.size, 8);
        assert_eq!(series.episodes.len(), 3);
        let coverage = series.coverage(&json!({
            "match_status": "Eşleşti",
            "episodes": [
                {"season": 1, "number": 1, "airdate":"2024-01-01"},
                {"season": 1, "number": 3, "airdate":"2024-01-03"},
                {"season": 1, "number": 5, "airdate":"2024-02-01"}
            ],
        }), "2024-01-03").unwrap();
        assert_eq!(coverage.expected, 2);
        assert_eq!(coverage.missing, [Episode { season: 1, number: 3 }]);
        assert!(media_inventory(&root.0, &AtomicBool::new(true)).unwrap().cancelled);
    }

    #[test]
    fn imported_cache_uses_group_keys_and_ignores_outdated_selection() {
        let root = fixture();
        let settings = TestDirectory::new();
        let data = json!({"version": 1, "records": {
            "Dizi|strasse|": {
                "selected_show_id": 42,
                "tvmaze": {"match_status": "Eşleşti", "show_id": 42, "episodes": [
                    {"season": 1, "number": 1, "airdate": "2024-01-01"},
                    {"season": 1, "number": 3, "airdate": "2024-01-02"},
                    {"season": 1, "number": 5, "airdate": "2027-01-01"}
                ]}
            }
        }});
        let bytes = serde_json::to_vec(&data).unwrap();
        let path = settings.0.join("arsiv_analiz.json");
        fs::write(&path, &bytes).unwrap();
        let mut cache = crate::archive::providers::load_cache(&settings.0).unwrap();
        let result = media_inventory(&root.0, &AtomicBool::new(false)).unwrap();
        let series = result.groups.iter().find(|group| group.series).unwrap();
        let coverage = series.cached_coverage(&cache, "2026-11-30").unwrap();
        assert_eq!(coverage.expected, 2);
        assert_eq!(coverage.missing, [Episode { season: 1, number: 3 }]);
        cache.get_mut(&series.key).unwrap()["selected_show_id"] = json!(99);
        assert!(series.cached_coverage(&cache, "2026-11-30").is_none());
        assert_eq!(fs::read(path).unwrap(), bytes);
    }

    #[test]
    #[ignore = "requires MEDIASIST_TEST_PYTHON and MEDIASIST_TEST_LEGACY_FILES"]
    fn media_grouping_matches_legacy_python_scan() {
        let root = fixture();
        let rust = media_inventory(&root.0, &AtomicBool::new(false)).unwrap();
        let mut groups: Vec<_> = rust.groups.iter().collect();
        groups.sort_by_key(|group| &group.key);
        let groups: Vec<_> = groups.iter().map(|group| json!({
            "key": group.key,
            "files": group.files,
            "size": group.size,
            "episodes": group.episodes.iter().map(|episode| [episode.season, episode.number]).collect::<Vec<_>>(),
        })).collect();
        let python = std::env::var_os("MEDIASIST_TEST_PYTHON").expect("set Python path");
        let legacy = std::env::var_os("MEDIASIST_TEST_LEGACY_FILES").expect("set Python modules path");
        let output = std::process::Command::new(python)
            .args(["-I", "-B", "-c",
                "import json,sys\nsys.path.insert(0, sys.argv[1])\nfrom ArsivAnalizi import scan_local\nimport Profiller\nProfiller.video_properties=lambda path: {}\nresult=scan_local(sys.argv[2])\nprint(json.dumps({'groups':[dict(key=x['key'],files=x['files'],size=x['size'],episodes=sorted(x['episodes'])) for x in sorted(result['groups'],key=lambda x:x['key'])],'videos':result['video_count'],'warnings':len(result['warnings'])}))"
            ])
            .arg(legacy)
            .arg(&root.0)
            .output()
            .unwrap();
        assert!(output.status.success(), "{}", String::from_utf8_lossy(&output.stderr));
        assert_eq!(serde_json::from_slice::<Value>(&output.stdout).unwrap(), json!({
            "groups": groups, "videos": rust.video_count, "warnings": rust.metadata_issues.len(),
        }));
    }
}
