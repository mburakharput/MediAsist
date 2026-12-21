use regex::Regex;
use std::{path::Path, sync::LazyLock};

mod preview;
pub(crate) use preview::title_case_production_title;
pub use preview::{NamingKind, PreviewError, PreviewProfile, preview_target};
pub(crate) use preview::episode_number;
pub(crate) mod metadata;
pub use metadata::{MetadataError, filename_metadata, split_aka_title};
#[cfg(windows)]
mod plan;
#[cfg(windows)]
pub use plan::{PlanIssue, RenameEntry, check_rename_plan};
#[cfg(windows)]
mod apply;
#[cfg(windows)]
pub use apply::{BatchError, BatchItem, RollbackFailure, execute_batch};

static BRACKETED_GROUP: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?:-|[. _])(\[[A-Za-z0-9][A-Za-z0-9_-]*\])\n?\z").unwrap()
});
static DASH_GROUP: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"-([A-Za-z0-9][A-Za-z0-9_]*)\n?\z").unwrap());
static PROFILE_GROUP: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(concat!(
        r"(?i)(?:x26[45]|HEVC|AVC|AV1|H\.?26[45]|\d{1,2}CH)(?:[. _]+| - )",
        r"(?-i:([A-Za-zİıſK][A-Za-z0-9İıſK]*))\n?\z"
    ))
    .unwrap()
});
static TECH_LABEL: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?i)\A(?:HEVC|AVC|AV1|HDR|HDR10|DV|DoV[iİı]|AAC|AC3|DTS|x26[45]|H26[45])\z")
        .unwrap()
});

/// Extracts a release-group label from the file name using legacy precedence.
pub fn release_group(path: &Path) -> Option<&str> {
    let name = path.file_name()?.to_str()?;
    // Python 3.12 treats a final dot as part of the stem.
    let stem = if name.ends_with('.') {
        name
    } else {
        path.file_stem()?.to_str()?
    };
    if let Some(group) = BRACKETED_GROUP
        .captures(stem)
        .or_else(|| DASH_GROUP.captures(stem))
    {
        return group.get(1).map(|value| value.as_str());
    }
    let group = PROFILE_GROUP.captures(stem)?.get(1)?.as_str();
    (!TECH_LABEL.is_match(group)).then_some(group)
}

/// Normalizes profile codec labels using the legacy `Profiller.codec_label` rules.
pub fn codec_label(value: &str) -> &str {
    let value =
        value.trim_matches(|ch: char| ch.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&ch));
    let Some(prefix) = value.get(..4) else {
        return value;
    };
    let (suffix, normalized) = if prefix.eq_ignore_ascii_case("x265") {
        ("HEVC", "x265 HEVC")
    } else if prefix.eq_ignore_ascii_case("x264") {
        ("AVC", "x264 AVC")
    } else {
        return value;
    };
    let rest = &value[4..];
    let label = rest.trim_start_matches(['.', ' ', '_', '-']);
    if rest.is_empty() || (label.len() < rest.len() && label.eq_ignore_ascii_case(suffix)) {
        normalized
    } else {
        value
    }
}

/// Pure title normalization for the native UI. Matches the archived safe-title contract.
/// This is display/filename normalization, not a substitute for destination path validation.
pub fn normalize_title(title: &str) -> Option<String> {
    if title.chars().count() > 512 || title.chars().any(|c| c.is_control() && !c.is_whitespace()) {
        return None;
    }
    let filtered: String = title.chars().filter(|c| !matches!(*c, '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*')).collect();
    Some(filtered.split_whitespace().collect::<Vec<_>>().join(".").trim_matches('.').to_owned())
}

#[cfg(test)]
mod tests {
    #[test]
    fn native_title_matches_recorded_legacy_contract() {
        let cases: Vec<serde_json::Value> = serde_json::from_str(include_str!(
            "../../contracts/v1/naming_safe_title.fixture.json"
        )).unwrap();
        for case in cases {
            assert_eq!(super::normalize_title(case["title"].as_str().unwrap()).as_deref(), case["expected"].as_str());
        }
        assert!(super::normalize_title(&"a".repeat(513)).is_none());
        assert!(super::normalize_title("a\0b").is_none());
    }

    use std::path::Path;

    #[test]
    fn matches_legacy_release_group_examples() {
        let cases: Vec<(String, Option<String>)> = serde_json::from_str(include_str!(
            "../../contracts/v1/naming_release_group.fixture.json"
        ))
        .unwrap();
        for (path, expected) in cases {
            assert_eq!(super::release_group(Path::new(&path)), expected.as_deref(), "{path:?}");
        }
    }

    #[test]
    fn matches_legacy_codec_label_examples() {
        let cases: Vec<[String; 2]> = serde_json::from_str(include_str!(
            "../../contracts/v1/naming_codec_label.fixture.json"
        ))
        .unwrap();
        for [value, expected] in cases {
            assert_eq!(super::codec_label(&value), expected, "{value:?}");
        }
    }
}
