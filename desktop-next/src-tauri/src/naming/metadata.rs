use super::{NamingKind, codec_label, preview::episode_number, release_group};
use regex::Regex;
use std::{collections::BTreeMap, path::Path, sync::LazyLock};

const FIELDS: &[&str] = &[
    "title", "year", "season", "number", "number_last", "episode_title",
    "resolution", "bit", "source", "codec", "group", "audio", "channels",
    "language", "hdr", "edition", "start_year", "end_year", "season_first", "season_last",
];
static EPISODE_X: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?i)(^|[^a-z0-9])(\d{1,2})x(\d{1,3})([^0-9]|$)").expect("valid episode pattern")
});
static EPISODE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?i)((?:S(\d{1,2}))?E(\d{1,3})((?:-?E\d{1,3}|-\d{1,3})*))(?:[^\d]|\z)").unwrap()
});
static YEAR: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\b((?:19|20)\d{2})\b").unwrap());
static TECH_START: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?i)(?:^|[. _-])(?:\d{3,4}p|\d+bit|WEBRip|WEB-DL|BluRay|x26[45])").unwrap()
});
static TAIL_TECH: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?i)\b(?:\d{3,4}p|\d+bit|WEB(?:Rip|-?DL)?|BluRay|BDRip|HDTV|DVDRip|x26[45]|H\.?26[45]|HEVC|AVC|AAC|AC3|EAC3|DDP|DTS(?:-?HD)?|HDR(?:10\+?)?|DoVi|HINDI|ENGLISH|TURKISH|TAMIL|TELUGU|MALAYALAM|KANNADA|BENGALI|MARATHI|PUNJABI|KOREAN|JAPANESE|CHINESE|MANDARIN|CANTONESE|FRENCH|GERMAN|SPANISH|ITALIAN|PORTUGUESE|RUSSIAN|ARABIC|DUTCH|SWEDISH|NORWEGIAN|DANISH|FINNISH|POLISH|CZECH|GREEK|HEBREW|THAI|VIETNAMESE|INDONESIAN|PERSIAN|DUAL|MULTI|DUBBED|SUBBED|REPACK|PROPER|EXTENDED|UNRATED|UNCUT|INTERNAL|HYBRID|REMUX|AMZN|NF|DSNP|ATVP|HMAX)\b").unwrap()
});
static NUMBER: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\d+").unwrap());
static SEPARATOR: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"[._]+").unwrap());
static AKA_SPLIT: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(?i)(?:^|[\s._-])a\.?\s*k\.?\s*a\.?(?:[\s._-]|$)").unwrap());
static SOURCE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"(?i)(?:^|[^a-z0-9])(WEB[ ._-]?DL|WEB[ ._-]?Rip|Blu[ ._-]?Ray|BDRip|BRRip|HDTV|DVDRip|REMUX|WEB)(?:[^a-z0-9]|$)").unwrap()
});
static TECH: LazyLock<Vec<(&'static str, Regex)>> = LazyLock::new(|| {
    [
        ("resolution", r"(?i)\b(\d{3,4}p|4K|8K)\b"),
        ("bit", r"(?i)\b((?:8|10|12)bit)\b"),
        ("codec", r"(?i)\b(x26[45]|H\.?26[45]|HEVC|AVC|AV1)\b"),
        ("audio", r"(?i)\b(TrueHD|DTS(?:-HD)?|AAC|AC3|EAC3|DDP|Atmos)\b"),
        ("channels", r"(?i)([257]\.1|\d{1,2}CH)"),
        ("hdr", r"(?i)\b(HDR10\+|HDR10|HDR|DoVi|DV)"),
    ].into_iter().map(|(key, expr)| (key, Regex::new(expr).unwrap())).collect()
});

#[derive(Debug, PartialEq, Eq)]
pub enum MetadataError {
    InvalidPath,
    NonconsecutiveEpisodes,
}

fn decimal(ch: char) -> bool {
    let mut buffer = [0; 4];
    NUMBER.is_match(ch.encode_utf8(&mut buffer))
}

pub fn split_aka_title(raw: &str) -> (String, Option<String>) {
    if let Some(m) = AKA_SPLIT.find(raw) {
        let primary = raw[..m.start()].trim_matches([' ', '(', ')', '-']);
        let alt = raw[m.end()..].trim_matches([' ', '(', ')', '-']);
        if !primary.is_empty() {
            let alt_opt = (!alt.is_empty() && !alt.eq_ignore_ascii_case(primary))
                .then(|| alt.to_owned());
            return (primary.to_owned(), alt_opt);
        }
    }
    (raw.trim_matches([' ', '(', ')', '-']).to_owned(), None)
}

/// Reads metadata from a filename only, using the same rules as the legacy
/// profile parser when external video probing is disabled.
pub fn filename_metadata(
    path: &Path,
    kind: NamingKind,
) -> Result<BTreeMap<String, String>, MetadataError> {
    let name = path.file_name().and_then(|name| name.to_str()).ok_or(MetadataError::InvalidPath)?;
    let stem = if name.ends_with('.') {
        name
    } else {
        path.file_stem().and_then(|stem| stem.to_str()).ok_or(MetadataError::InvalidPath)?
    };
    let normalized;
    let stem = if matches!(kind, NamingKind::Dizi) && EPISODE_X.is_match(stem) {
        normalized = EPISODE_X.replace(stem, "${1}S${2}E${3}${4}");
        normalized.as_ref()
    } else {
        stem
    };
    let mut data: BTreeMap<_, _> = FIELDS.iter()
        .map(|field| ((*field).to_owned(), String::new()))
        .collect();
    let episode = matches!(kind, NamingKind::Dizi).then(|| {
        EPISODE.captures_iter(stem).find(|candidate| {
            let span = candidate.get(1).expect("episode span");
            !stem[..span.start()].chars().next_back().is_some_and(|ch| ch.is_ascii_alphanumeric())
        })
    }).flatten();
    let year = YEAR.captures(stem).and_then(|captures| captures.get(1));
    let tech_start = TECH_START.find(stem);
    let cut = [
        episode.as_ref().and_then(|captures| captures.get(1)),
        year,
        tech_start,
    ].into_iter().flatten().map(|span| span.start()).min().unwrap_or(stem.len());
    let raw_title = SEPARATOR.replace_all(&stem[..cut], " ");
    let (primary_title, alt_title) = split_aka_title(raw_title.as_ref());
    data.insert("title".into(), primary_title);
    if let Some(alt) = alt_title {
        data.insert("alt_title".into(), alt);
    }
    if let Some(year) = year {
        data.insert("year".into(), year.as_str().into());
    }
    if let Some(episode) = episode {
        let span = episode.get(1).expect("episode span");
        let season = episode.get(2).map_or("01", |value| value.as_str());
        let first = episode.get(3).expect("episode number").as_str();
        let rest = episode.get(4).expect("episode suffix").as_str();
        if !rest.is_empty() {
            let numbers: Vec<_> = std::iter::once(first)
                .chain(NUMBER.find_iter(rest).map(|number| number.as_str()))
                .map(|number| episode_number(number, 999).map_err(|_| MetadataError::NonconsecutiveEpisodes))
                .collect::<Result<_, _>>()?;
            let last = *numbers.last().expect("episode numbers");
            let consecutive = numbers.windows(2).all(|pair| pair[1] == pair[0] + 1);
            if !(consecutive || (numbers.len() == 2 && rest.starts_with('-') && last > numbers[0])) {
                return Err(MetadataError::NonconsecutiveEpisodes);
            }
            data.insert("number_last".into(), last.to_string());
        }
        data.insert("season".into(), season.to_owned());
        data.insert("number".into(), first.to_owned());
        let tail = &stem[span.end()..];
        let title = TAIL_TECH.find(tail).map_or(tail, |span| {
            let prefix = tail[..span.start()].trim_end_matches([' ', '.', '_', '-']);
            prefix.strip_suffix('(').unwrap_or(prefix)
        });
        data.insert("episode_title".into(), SEPARATOR.replace_all(title, " ").trim_matches([' ', '-']).to_owned());
    }
    for (key, regex) in TECH.iter() {
        if let Some(value) = regex.captures_iter(stem).filter_map(|captures| captures.get(1))
            .find(|span| match *key {
                "channels" => !stem[..span.start()].chars().next_back().is_some_and(decimal)
                    && !stem[span.end()..].chars().next().is_some_and(decimal),
                "hdr" => !stem[span.end()..].chars().next().is_some_and(|ch| ch.is_alphanumeric() || ch == '_'),
                _ => true,
            })
        {
            data.insert((*key).into(), value.as_str().into());
        }
    }
    let parent = path.parent().and_then(Path::file_name).and_then(|name| name.to_str());
    if let Some(source) = SOURCE.captures(stem).or_else(|| parent.and_then(|name| SOURCE.captures(name))) {
        let raw = &source[1];
        let normalized = raw.to_ascii_lowercase().replace([' ', '.', '_', '-'], "");
        let label = match normalized.as_str() {
            "webdl" => "WEB-DL",
            "webrip" if !raw.eq_ignore_ascii_case("WEBRip") => "WEBRip",
            "bluray" if !raw.eq_ignore_ascii_case("BluRay") => "BluRay",
            _ => raw,
        };
        data.insert("source".into(), label.to_owned());
    }
    let codec = codec_label(&data["codec"]).to_owned();
    data.insert("codec".into(), codec);
    if let Some(group) = release_group(path) {
        data.insert("group".into(), group.into());
    }
    Ok(data)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(serde::Deserialize)]
    struct Case {
        path: String,
        kind: NamingKind,
        fields: Option<BTreeMap<String, String>>,
    }

    #[test]
    fn reads_source_from_release_folder_when_the_episode_name_omits_it() {
        let metadata = filename_metadata(Path::new("Show.S01.HINDI.720p.10bit.WEBRip-PSA/Show.S01E01.720p.mkv"), NamingKind::Dizi).unwrap();
        assert_eq!(metadata["source"], "WEBRip");
        let metadata = filename_metadata(Path::new("Show.S01.WEBRip/Show_S01E01_WEB_DL_720p.mkv"), NamingKind::Dizi).unwrap();
        assert_eq!(metadata["source"], "WEB-DL");
    }

    #[test]
    fn filename_metadata_matches_legacy_cases() {
        let cases: Vec<Case> = serde_json::from_str(include_str!(
            "../../../contracts/v1/naming_metadata.fixture.json"
        )).unwrap();
        for case in cases {
            let result = filename_metadata(Path::new(&case.path), case.kind);
            if let Some(fields) = case.fields {
                let result = result.unwrap();
                for (key, value) in fields {
                    assert_eq!(result[&key], value, "{}: {key}", case.path);
                }
            } else {
                assert_eq!(result, Err(MetadataError::NonconsecutiveEpisodes), "{}", case.path);
            }
        }
    }

    #[test]
    fn removes_technical_block_opener_but_keeps_parentheses_in_episode_title() {
        let path = Path::new("Show - S01E01 - Pilot (Part One) (1080p Bluray x265 10bit AAC 2.0 RCVR) [UTR].mkv");
        let metadata = filename_metadata(path, NamingKind::Dizi).unwrap();
        assert_eq!(metadata["episode_title"], "Pilot (Part One)");
        assert_eq!(metadata["group"], "[UTR]");
    }

    #[test]
    fn episode_title_containing_aac_or_web_substring_is_not_truncated() {
        let meta = filename_metadata(
            Path::new("Panchayat.S02E01.Naach.720p.8bit.x265.HEVC-PSA.mkv"),
            NamingKind::Dizi,
        ).unwrap();
        assert_eq!(meta["episode_title"], "Naach");
        assert_eq!(meta["resolution"], "720p");
    }
}
