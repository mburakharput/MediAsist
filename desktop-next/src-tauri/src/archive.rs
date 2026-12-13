use crate::file_safety::{
    ExistingPathError, FileIdentity, FingerprintError, inspect_existing, inspect_root,
    open_existing_file, publish_bytes, windows_relative_path, PublishError,
};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs, io,
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
};

pub mod providers;
pub mod media_zip;
pub mod media_rar;
mod media;
pub use media::{MediaGroup, MediaInventory, media_inventory};
pub(crate) use media::{find_series, group_entries};

#[derive(Debug, PartialEq, Eq)]
pub struct ArchiveEntry {
    pub relative: String,
    pub size: u64,
}

#[derive(Debug)]
pub enum ArchiveIssue {
    Directory(PathBuf, io::Error),
    InvalidName(PathBuf),
    Entry(ExistingPathError),
    Fingerprint(String, FingerprintError),
}

#[derive(Debug, Default)]
pub struct Inventory {
    pub entries: Vec<ArchiveEntry>,
    pub issues: Vec<ArchiveIssue>,
    pub cancelled: bool,
}

/// Walks a trusted local archive root without opening reparse-point entries.
pub fn inventory(root: &Path, cancel: &AtomicBool) -> Result<Inventory, ExistingPathError> {
    let (root, _) = inspect_root(root)?;
    let mut result = Inventory::default();
    let mut stack = vec![PathBuf::new()];
    while let Some(directory) = stack.pop() {
        if cancel.load(Ordering::Relaxed) {
            result.cancelled = true;
            break;
        }
        if let Some(relative) = directory.to_str().filter(|value| !value.is_empty()) {
            match inspect_existing(&root, relative) {
                Ok(metadata) if metadata.is_dir() => {}
                Ok(_) | Err(ExistingPathError::Redirect(_)) => continue,
                Err(error) => {
                    result.issues.push(ArchiveIssue::Entry(error));
                    continue;
                }
            }
        }
        let full = root.join(&directory);
        let entries = match fs::read_dir(&full) {
            Ok(entries) => entries,
            Err(error) => {
                result.issues.push(ArchiveIssue::Directory(full, error));
                continue;
            }
        };
        let mut entries: Vec<_> = entries
            .filter_map(|entry| match entry {
                Ok(entry) => Some(entry.file_name()),
                Err(error) => {
                    result.issues.push(ArchiveIssue::Directory(full.clone(), error));
                    None
                }
            })
            .collect();
        entries.sort_unstable();
        let mut child_dirs = Vec::new();
        for name in entries {
            if cancel.load(Ordering::Relaxed) {
                result.cancelled = true;
                return Ok(result);
            }
            let relative = directory.join(name);
            let Some(relative_text) = relative.to_str() else {
                result.issues.push(ArchiveIssue::InvalidName(relative));
                continue;
            };
            match inspect_existing(&root, relative_text) {
                Ok(metadata) if metadata.is_dir() => child_dirs.push(relative),
                Ok(metadata) if metadata.is_file() => result.entries.push(ArchiveEntry {
                    relative: relative_text.replace('\\', "/"),
                    size: metadata.len(),
                }),
                Ok(_) | Err(ExistingPathError::Redirect(_)) => {}
                Err(error) => result.issues.push(ArchiveIssue::Entry(error)),
            }
        }
        stack.extend(child_dirs.into_iter().rev());
    }
    result.cancelled |= cancel.load(Ordering::Relaxed);
    Ok(result)
}

#[derive(Debug, Default)]
pub struct DuplicateScan {
    pub groups: Vec<DuplicateGroup>,
    pub issues: Vec<ArchiveIssue>,
    pub files: usize,
    pub hashed: usize,
    pub cancelled: bool,
}

#[derive(Debug)]
pub struct DuplicateGroup {
    pub paths: Vec<String>,
    pub size: u64,
    pub sha256: [u8; 32],
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct IntegrityRecord {
    pub path: String,
    pub size: u64,
    pub sha256: String,
}

#[derive(Debug, Default)]
pub struct IntegritySnapshot {
    pub records: Vec<IntegrityRecord>,
    pub issues: Vec<ArchiveIssue>,
    pub cancelled: bool,
    unreadable: BTreeSet<String>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum IntegrityState {
    Same,
    Changed,
    New,
    Missing,
    Unreadable,
    Unverified,
}

#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub struct Episode {
    pub season: u16,
    pub number: u16,
}

#[derive(Debug)]
pub struct BroadcastEpisode {
    pub episode: Episode,
    pub airdate: String,
}

#[derive(Debug, PartialEq, Eq)]
pub struct EpisodeCoverage {
    pub expected: usize,
    pub missing: Vec<Episode>,
}

/// Computes coverage for an already matched series using ISO date strings.
pub fn episode_coverage(
    owned: impl IntoIterator<Item = Episode>,
    aired: &[BroadcastEpisode],
    today: &str,
) -> EpisodeCoverage {
    let owned: BTreeSet<_> = owned.into_iter().collect();
    let expected: BTreeSet<_> = aired.iter()
        .filter(|entry| !entry.airdate.is_empty() && entry.airdate.as_str() <= today)
        .map(|entry| entry.episode)
        .collect();
    EpisodeCoverage {
        expected: expected.len(),
        missing: expected.difference(&owned).copied().collect(),
    }
}

pub fn snapshot(root: &Path, cancel: &AtomicBool) -> Result<IntegritySnapshot, ExistingPathError> {
    snapshot_excluding(root, None, cancel)
}

pub fn snapshot_excluding(
    root: &Path, excluded_relative: Option<&str>, cancel: &AtomicBool,
) -> Result<IntegritySnapshot, ExistingPathError> {
    use std::fmt::Write as _;

    let excluded = excluded_relative.map(str::to_uppercase);
    let Inventory { entries, issues, cancelled } = inventory(root, cancel)?;
    let mut result = IntegritySnapshot { issues, cancelled, ..Default::default() };
    if result.cancelled {
        return Ok(result);
    }
    for entry in entries {
        if excluded.as_ref().is_some_and(|name| &entry.relative.to_uppercase() == name) {
            continue;
        }
        if cancel.load(Ordering::Relaxed) {
            result.cancelled = true;
            break;
        }
        let mut file = match open_existing_file(root, &entry.relative) {
            Ok(file) => file,
            Err(error) => {
                result.unreadable.insert(entry.relative);
                result.issues.push(ArchiveIssue::Entry(error));
                continue;
            }
        };
        match file.fingerprint(cancel) {
            Ok(fingerprint) if fingerprint.size == entry.size => {
                let mut sha256 = String::with_capacity(64);
                for byte in fingerprint.sha256 {
                    write!(&mut sha256, "{byte:02x}").expect("writing to a String");
                }
                result.records.push(IntegrityRecord {
                    path: entry.relative,
                    size: fingerprint.size,
                    sha256,
                });
            }
            Err(FingerprintError::Cancelled) => {
                result.cancelled = true;
                break;
            }
            outcome => {
                result.unreadable.insert(entry.relative.clone());
                result.issues.push(ArchiveIssue::Fingerprint(
                    entry.relative,
                    outcome.err().unwrap_or(FingerprintError::Conflict),
                ));
            }
        }
    }
    Ok(result)
}

pub fn load_integrity_manifest(root: &Path, relative: &str) -> Result<Vec<IntegrityRecord>, String> {
    use std::io::Read;
    let mut manifest = open_existing_file(root, relative)
        .map_err(|_| "Bütünlük kaydı açılamadı.")?;
    let mut bytes = Vec::new();
    manifest.reader().take(64 * 1024 * 1024 + 1).read_to_end(&mut bytes)
        .map_err(|_| "Bütünlük kaydı okunamadı.")?;
    parse_integrity_manifest(&bytes).map_err(|_| "Geçersiz veya desteklenmeyen bütünlük kaydı.".into())
}

/// Reads the legacy manifest format from bytes, including a possible UTF-8 BOM.
pub fn parse_integrity_manifest(data: &[u8]) -> Result<Vec<IntegrityRecord>, &'static str> {
    #[derive(serde::Deserialize)]
    struct Manifest {
        format: String,
        files: Vec<IntegrityRecord>,
    }
    if data.len() > 64 * 1024 * 1024 {
        return Err("manifest too large");
    }
    let data = data.strip_prefix(b"\xef\xbb\xbf").unwrap_or(data);
    let manifest: Manifest = serde_json::from_slice(data).map_err(|_| "invalid manifest")?;
    if manifest.format != "MediAsist-SHA256-1" {
        return Err("unsupported manifest version");
    }
    let mut seen = BTreeSet::new();
    for record in &manifest.files {
        if record.path.contains('\\')
            || windows_relative_path(&record.path).is_err()
            || !seen.insert(record.path.to_uppercase())
            || record.sha256.len() != 64
            || !record.sha256.bytes().all(|ch| matches!(ch, b'0'..=b'9' | b'a'..=b'f'))
        {
            return Err("invalid or duplicate record");
        }
    }
    Ok(manifest.files)
}

#[derive(Debug)]
pub enum ManifestSaveError {
    Incomplete,
    Invalid,
    Publish(PublishError),
}

pub fn save_integrity_manifest(
    root: &Path,
    target: &str,
    snapshot: &IntegritySnapshot,
    cancel: &AtomicBool,
) -> Result<(), ManifestSaveError> {
    if snapshot.cancelled || !snapshot.issues.is_empty() || cancel.load(Ordering::Relaxed) {
        return Err(ManifestSaveError::Incomplete);
    }
    let data = serde_json::to_vec_pretty(&serde_json::json!({
        "format": "MediAsist-SHA256-1",
        "files": snapshot.records,
    })).map_err(|_| ManifestSaveError::Invalid)?;
    parse_integrity_manifest(&data).map_err(|_| ManifestSaveError::Invalid)?;
    publish_bytes(root, target, &data, cancel).map_err(ManifestSaveError::Publish)
}

pub fn compare_snapshot<'a>(
    baseline: &'a [IntegrityRecord],
    current: &'a IntegritySnapshot,
) -> Vec<(&'a IntegrityRecord, IntegrityState)> {
    let mut rows = BTreeMap::new();
    for record in baseline {
        let state = if current.unreadable.contains(&record.path) {
            IntegrityState::Unreadable
        } else if current.cancelled || !current.issues.is_empty() {
            IntegrityState::Unverified
        } else {
            IntegrityState::Missing
        };
        rows.insert(record.path.as_str(), (record, state));
    }
    for record in &current.records {
        let state = match rows.get(record.path.as_str()) {
            Some((before, _)) if *before == record => IntegrityState::Same,
            Some(_) => IntegrityState::Changed,
            None => IntegrityState::New,
        };
        rows.insert(record.path.as_str(), (record, state));
    }
    rows.into_values().collect()
}

/// Reports duplicate contents among files with the same size. Multiple names
/// for one physical file are counted once.
pub fn duplicates(root: &Path, cancel: &AtomicBool) -> Result<DuplicateScan, ExistingPathError> {
    let Inventory { entries, issues, cancelled } = inventory(root, cancel)?;
    let mut result = DuplicateScan { issues, files: entries.len(), cancelled, ..Default::default() };
    if result.cancelled {
        return Ok(result);
    }
    let mut by_size = BTreeMap::<_, Vec<_>>::new();
    for entry in entries {
        by_size.entry(entry.size).or_default().push(entry);
    }
    let mut by_digest = BTreeMap::<_, Vec<_>>::new();
    let mut identities = BTreeSet::new();
    for entry in by_size.into_values().filter(|group| group.len() > 1).flatten() {
        if cancel.load(Ordering::Relaxed) {
            result.cancelled = true;
            break;
        }
        let mut file = match open_existing_file(root, &entry.relative) {
            Ok(file) => file,
            Err(error) => {
                result.issues.push(ArchiveIssue::Entry(error));
                continue;
            }
        };
        let FileIdentity { volume_serial, file_index } = file.identity();
        if identities.contains(&(volume_serial, file_index)) {
            continue;
        }
        match file.fingerprint(cancel) {
            Ok(fingerprint) if fingerprint.size == entry.size => {
                identities.insert((volume_serial, file_index));
                by_digest.entry((entry.size, fingerprint.sha256))
                    .or_default().push(entry.relative);
                result.hashed += 1;
            }
            Err(FingerprintError::Cancelled) => {
                result.cancelled = true;
                break;
            }
            outcome => {
                let error = outcome.err().unwrap_or(FingerprintError::Conflict);
                result.issues.push(ArchiveIssue::Fingerprint(entry.relative, error));
            }
        }
    }
    result.groups = by_digest.into_iter().filter(|(_, paths)| paths.len() > 1)
        .map(|((size, sha256), paths)| DuplicateGroup { paths, size, sha256 }).collect();
    result.groups.sort_unstable_by(|a, b| a.paths.cmp(&b.paths));
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;

    #[test]
    fn integrity_comparison_excludes_the_selected_baseline_inside_the_archive() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        fs::write(root.0.join("same.mkv"), b"original").unwrap();
        fs::write(root.0.join("changed.mkv"), b"original").unwrap();
        let initial = snapshot(&root.0, &cancel).unwrap();
        save_integrity_manifest(&root.0, "manifest.json", &initial, &cancel).unwrap();
        assert!(save_integrity_manifest(&root.0, "manifest.json", &initial, &cancel).is_err());
        fs::write(root.0.join("changed.mkv"), b"changed").unwrap();
        fs::write(root.0.join("new.srt"), b"subtitle").unwrap();
        let baseline = load_integrity_manifest(&root.0, "manifest.json").unwrap();
        let current = snapshot_excluding(&root.0, Some("MANIFEST.JSON"), &cancel).unwrap();
        let states = compare_snapshot(&baseline, &current).into_iter()
            .map(|(record, state)| (record.path.as_str(), state)).collect::<Vec<_>>();
        assert_eq!(states, [("changed.mkv", IntegrityState::Changed),
            ("new.srt", IntegrityState::New), ("same.mkv", IntegrityState::Same)]);
    }

    #[test]
    fn coverage_counts_aired_episodes_once_and_preserves_specials() {
        let special = Episode { season: 0, number: 1 };
        let first = Episode { season: 1, number: 1 };
        let second = Episode { season: 1, number: 2 };
        let future = Episode { season: 1, number: 3 };
        let unknown = Episode { season: 1, number: 4 };
        let aired = [
            (second, "2026-02-01"), (special, "2025-12-31"), (first, "2026-01-01"),
            (second, "2026-02-01"), (future, "2026-02-02"), (unknown, ""),
        ].map(|(episode, airdate)| BroadcastEpisode { episode, airdate: airdate.into() });
        assert_eq!(
            episode_coverage([first], &aired, "2026-02-01"),
            EpisodeCoverage { expected: 3, missing: vec![special, second] }
        );
    }

    #[test]
    fn inventories_and_hashes_only_same_size_candidates() {
        use sha2::Digest;
        let root = TestDirectory::new();
        fs::create_dir(root.0.join("season")).unwrap();
        for (name, data) in [
            ("season/a.mkv", &b"one"[..]),
            ("b.mkv", &b"one"[..]),
            ("c.mkv", &b"two"[..]),
            ("unique.srt", &b"longer"[..]),
        ] {
            fs::write(root.0.join(name), data).unwrap();
        }
        let cancel = AtomicBool::new(false);
        let files = inventory(&root.0, &cancel).unwrap();
        assert!(files.issues.is_empty());
        assert_eq!(files.entries.len(), 4);
        let scan = duplicates(&root.0, &cancel).unwrap();
        assert!(scan.issues.is_empty());
        assert_eq!(scan.hashed, 3);
        assert_eq!(scan.groups.len(), 1);
        assert_eq!(scan.groups[0].paths, ["b.mkv", "season/a.mkv"]);
        assert_eq!(scan.groups[0].size, 3);
        assert_eq!(scan.groups[0].sha256, <[u8; 32]>::from(sha2::Sha256::digest(b"one")));
        assert!(duplicates(&root.0, &AtomicBool::new(true)).unwrap().cancelled);
        assert_eq!(fs::read(root.0.join("season/a.mkv")).unwrap(), b"one");
    }

    #[test]
    fn snapshot_reads_legacy_manifest_and_reports_changes() {
        let root = TestDirectory::new();
        for name in ["changed", "same", "new", "missing"] {
            fs::write(root.0.join(name), b"abc").unwrap();
        }
        let cancel = AtomicBool::new(false);
        let initial = snapshot(&root.0, &cancel).unwrap();
        let bytes = serde_json::to_vec(&serde_json::json!({
            "format": "MediAsist-SHA256-1",
            "files": initial.records.iter().filter(|record| record.path != "new").collect::<Vec<_>>()
        })).unwrap();
        let old = parse_integrity_manifest(&bytes).unwrap();
        fs::write(root.0.join("changed"), b"xyz").unwrap();
        fs::remove_file(root.0.join("missing")).unwrap();
        let current = snapshot(&root.0, &cancel).unwrap();
        let states: Vec<_> = compare_snapshot(&old, &current).into_iter()
            .map(|(record, state)| (record.path.as_str(), state)).collect();
        assert_eq!(states, [
            ("changed", IntegrityState::Changed),
            ("missing", IntegrityState::Missing),
            ("new", IntegrityState::New),
            ("same", IntegrityState::Same),
        ]);
        let interrupted = snapshot(&root.0, &AtomicBool::new(true)).unwrap();
        assert!(compare_snapshot(&old, &interrupted).iter()
            .all(|(_, state)| *state == IntegrityState::Unverified));
        let unsafe_manifest = String::from_utf8(bytes).unwrap().replace("missing", "../escape");
        assert!(parse_integrity_manifest(unsafe_manifest.as_bytes()).is_err());
    }

    #[test]
    fn saves_complete_manifests_without_overwriting_or_leaving_staging_files() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        fs::write(root.0.join("video.mkv"), b"abc").unwrap();
        let current = snapshot(&root.0, &cancel).unwrap();
        save_integrity_manifest(&root.0, "integrity.json", &current, &cancel).unwrap();
        let bytes = fs::read(root.0.join("integrity.json")).unwrap();
        assert_eq!(parse_integrity_manifest(&bytes).unwrap(), current.records);
        assert!(matches!(
            save_integrity_manifest(&root.0, "integrity.json", &current, &cancel),
            Err(ManifestSaveError::Publish(PublishError::Path(
                ExistingPathError::DestinationExists(_)
            )))
        ));
        assert!(matches!(
            save_integrity_manifest(&root.0, "cancelled.json", &current, &AtomicBool::new(true)),
            Err(ManifestSaveError::Incomplete)
        ));
        assert_eq!(fs::read(root.0.join("integrity.json")).unwrap(), bytes);
        assert_eq!(fs::read_dir(&root.0).unwrap().count(), 2);
    }

    #[test]
    #[ignore = "requires MEDIASIST_TEST_PYTHON and MEDIASIST_TEST_LEGACY_FILES"]
    fn integrity_manifest_round_trips_with_legacy_python() {
        let python = std::env::var_os("MEDIASIST_TEST_PYTHON").expect("set Python path");
        let legacy = std::env::var_os("MEDIASIST_TEST_LEGACY_FILES").expect("set legacy path");
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        fs::create_dir(root.0.join("media")).unwrap();
        fs::write(root.0.join("media/Bölüm.mkv"), b"abc").unwrap();
        let current = snapshot(&root.0.join("media"), &cancel).unwrap();
        save_integrity_manifest(&root.0, "rust.json", &current, &cancel).unwrap();
        let output = std::process::Command::new(python)
            .args([
                "-I", "-B", "-c",
                "import sys\nsys.path.insert(0, sys.argv[1])\nfrom DosyaButunlugu import read_manifest, scan, write_manifest\nold = scan(sys.argv[2], mode='snapshot')\nassert read_manifest(sys.argv[3])['files'] == old['records']\nwrite_manifest(sys.argv[4], old)",
            ])
            .arg(legacy)
            .arg(root.0.join("media"))
            .arg(root.0.join("rust.json"))
            .arg(root.0.join("python.json"))
            .output()
            .unwrap();
        assert!(output.status.success(), "{}", String::from_utf8_lossy(&output.stderr));
        let python_manifest = fs::read(root.0.join("python.json")).unwrap();
        assert_eq!(parse_integrity_manifest(&python_manifest).unwrap(), current.records);
    }
}
