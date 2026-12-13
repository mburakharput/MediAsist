use super::codec_label;
use crate::file_safety::windows_relative_path;
use regex::Regex;
use std::{
    collections::{BTreeMap, HashSet},
    path::{Path, PathBuf},
    sync::LazyLock,
};

const FIELDS: &[&str] = &[
    "title", "year", "episode", "episode_title", "resolution", "bit", "source", "codec", "group",
    "season_code", "episode_code", "audio", "channels", "language", "hdr", "edition",
];
static INVALID_NAME: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r#"[<>:"/\\|?*\x00-\x1f]+"#).unwrap());
static LEGACY_DEVICE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"(?i)\A(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\.|\z)").unwrap());
static DECIMAL: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\A\d\z").unwrap());

#[derive(Clone, Copy, Debug, serde::Deserialize)]
pub enum NamingKind {
    Film,
    Dizi,
}

#[derive(Debug, serde::Deserialize)]
pub struct PreviewProfile {
    pub fields: Vec<String>,
    pub separator: String,
    pub folder: String,
    #[serde(default)]
    pub group_separator: Option<String>,
    #[serde(default)]
    pub year_parentheses: bool,
    pub include_series_folder: Option<bool>,
    pub include_season_folder: Option<bool>,
    #[serde(default)]
    pub root_template: String,
    #[serde(default)]
    pub season_template: String,
    #[serde(default)]
    pub special_template: String,
    #[serde(default)]
    pub include_root_year: Option<bool>,
    #[serde(default)]
    pub include_root_resolution: bool,
}

#[derive(Debug, PartialEq, Eq)]
pub enum PreviewError {
    UnsupportedFolder,
    InvalidFields,
    InvalidSeparator,
    InvalidEpisode,
    MissingTitle,
    EmptyFilename,
    UnsafeFilename,
    InvalidTemplate,
    InvalidYear,
}

fn python_space(ch: char) -> bool {
    ch.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&ch)
}

fn text<'a>(values: &'a BTreeMap<String, String>, field: &str) -> &'a str {
    values.get(field).map_or("", String::as_str)
}

fn metadata_name(value: &str) -> Result<String, PreviewError> {
    let cleaned = INVALID_NAME.replace_all(value, " ");
    let parts: Vec<_> = cleaned
        .split(python_space)
        .filter(|part| !part.is_empty())
        .collect();
    let joined = parts.join(" ");
    let name = joined.trim_end_matches(['.', ' ']);
    if name.is_empty() {
        return Err(PreviewError::UnsafeFilename);
    }
    Ok(if LEGACY_DEVICE.is_match(name) {
        format!("_{name}")
    } else {
        name.to_owned()
    })
}

fn is_decimal(code: u32) -> bool {
    char::from_u32(code).is_some_and(|ch| DECIMAL.is_match(ch.encode_utf8(&mut [0; 4])))
}

pub(crate) fn episode_number(value: &str, max: u16) -> Result<u16, PreviewError> {
    if value.is_empty() {
        return Err(PreviewError::InvalidEpisode);
    }
    let mut number = 0u32;
    for ch in value.chars() {
        let digit = if let Some(ascii) = ch.to_digit(10) {
            ascii as u16
        } else {
            let code = ch as u32;
            if !is_decimal(code) {
                return Err(PreviewError::InvalidEpisode);
            }
            let first = (0..code).rev().take_while(|point| is_decimal(*point)).last();
            ((code - first.unwrap_or(code)) % 10) as u16
        };
        number = number * 10 + u32::from(digit);
        if number > u32::from(max) {
            return Err(PreviewError::InvalidEpisode);
        }
    }
    Ok(number as u16)
}

fn component(value: &str) -> Result<&str, PreviewError> {
    let value = value.trim_matches(python_space);
    if value.chars().count() > 240
        || INVALID_NAME.is_match(value)
        || LEGACY_DEVICE.is_match(value)
        || windows_relative_path(value).is_err()
    {
        return Err(PreviewError::UnsafeFilename);
    }
    Ok(value)
}

fn year_range(first: &str, last: &str) -> Result<String, PreviewError> {
    let year = |value: &str| {
        if value.chars().count() != 4 {
            return Err(PreviewError::InvalidYear);
        }
        episode_number(value, 9999).map_err(|_| PreviewError::InvalidYear)
    };
    let first_number = year(first)?;
    let last_trimmed = last.trim();
    if matches!(last_trimmed, "–" | "—" | "-") {
        return Ok(format!("{first} –"));
    }
    if !last_trimmed.is_empty() && year(last_trimmed)? < first_number {
        return Err(PreviewError::InvalidYear);
    }
    Ok(if first == last_trimmed || last_trimmed.is_empty() {
        first.to_owned()
    } else {
        format!("{first}–{last_trimmed}")
    })
}

fn render_folder(template: &str, values: &BTreeMap<String, String>) -> Result<Option<String>, PreviewError> {
    const ALLOWED: &[&str] = &[
        "title", "year", "resolution", "season", "season_number", "season_int", "series_years", "season_years",
        "start_year", "end_year", "season_first", "season_last",
    ];
    if template.is_empty() {
        return Ok(None);
    }
    let mut chars = template.chars().peekable();
    let mut output = String::new();
    while let Some(ch) = chars.next() {
        match ch {
            '{' | '}' if chars.next_if_eq(&ch).is_some() => output.push(ch),
            '{' => {
                let mut field = String::new();
                loop {
                    match chars.next() {
                        Some('}') => break,
                        Some(ch) if ch != '{' => field.push(ch),
                        _ => return Err(PreviewError::InvalidTemplate),
                    }
                }
                // An empty format spec is equivalent to a plain Python field.
                let key = field.strip_suffix(':').unwrap_or(&field);
                let value = text(values, key);
                if !ALLOWED.contains(&key) || value.trim_matches(python_space).is_empty() {
                    return Err(PreviewError::InvalidTemplate);
                }
                output.push_str(value);
            }
            '}' => return Err(PreviewError::InvalidTemplate),
            _ => output.push(ch),
        }
    }
    Ok(Some(component(&output)?.to_owned()))
}

fn preview_folders(
    profile: &PreviewProfile,
    kind: NamingKind,
    mut values: BTreeMap<String, String>,
) -> Result<Vec<String>, PreviewError> {
    const SINGLE: &str = "Mini dizi / tek sezon / belgesel";
    let folder = profile.folder.as_str();
    if folder == "Klasörleme yok" {
        return Ok(Vec::new());
    }
    if matches!(kind, NamingKind::Film) {
        let include_root = profile.include_series_folder.unwrap_or(true);
        if !include_root {
            if folder == "Özel şablon" {
                return Err(PreviewError::InvalidTemplate);
            }
            return Ok(Vec::new());
        }
        let want_year = profile.include_root_year.unwrap_or(folder != "Film Klasörü (Yılsız)");
        let want_res = profile.include_root_resolution || folder == "Film Klasörü + Çözünürlük";
        let has_year = want_year && !text(&values, "year").is_empty();
        let has_res = want_res && !text(&values, "resolution").is_empty();
        let tpl = match folder {
            "Film Klasörü" | "Film Klasörü (Yılsız)" | "Film Klasörü + Çözünürlük" => match (has_year, has_res) {
                (true, true) => "{title} ({year}) [{resolution}]",
                (true, false) => "{title} ({year})",
                (false, true) => "{title} [{resolution}]",
                (false, false) => "{title}",
            },
            "Özel şablon" => &*profile.root_template,
            _ => return Err(PreviewError::UnsupportedFolder),
        };
        return render_folder(tpl, &values).map(|opt| opt.into_iter().collect());
    }
    let season = episode_number(text(&values, "season"), 99)?;
    let allow_extra_years = text(&values, "append_folder_years") == "1";
    let has_series_years = allow_extra_years && !text(&values, "start_year").is_empty();
    let has_season_years = allow_extra_years && !text(&values, "season_first").is_empty();
    let (mut series, mut season_folder) = match folder {
        SINGLE => (
            if has_series_years {
                "{title} ({series_years})"
            } else if !text(&values, "start_year").is_empty() || !text(&values, "year").is_empty() {
                "{title} ({year})"
            } else {
                "{title}"
            },
            "",
        ),
        "Mini dizi (Yılsız)" => ("{title}", ""),
        "Özel Arşiv Formatım" => (
            if !text(&values, "start_year").is_empty() { "{title} ({series_years})" } else { "{title}" },
            if !text(&values, "season_first").is_empty() { "{title} {season} ({season_years})" } else { "{title} {season}" },
        ),
        "Dizi Adı S01" => (
            if has_series_years { "{title} ({series_years})" } else { "{title}" },
            if has_season_years { "{title} {season} ({season_years})" } else { "{title} {season}" },
        ),
        "S01 - Yapım Adı" => (
            if has_series_years { "{title} ({series_years})" } else { "{title}" },
            if has_season_years { "{season} - {title} ({season_years})" } else { "{season} - {title}" },
        ),
        "Yapım Adı - 1. Sezon" => (
            if has_series_years { "{title} ({series_years})" } else { "{title}" },
            if has_season_years { "{title} - {season_int}. Sezon ({season_years})" } else { "{title} - {season_int}. Sezon" },
        ),
        "Standart Sezon Düzeni" => (
            if has_series_years { "{title} ({series_years})" } else { "{title}" },
            if has_season_years { "Season {season_number} ({season_years})" } else { "Season {season_number}" },
        ),
        "Türkçe Klasörleme" => (
            if has_series_years { "{title} ({series_years})" } else { "{title}" },
            if has_season_years { "Sezon {season_number} ({season_years})" } else { "Sezon {season_number}" },
        ),
        "Türkçe Sıralı" => (
            if has_series_years { "{title} ({series_years})" } else { "{title}" },
            if has_season_years { "{season_int}. Sezon ({season_years})" } else { "{season_int}. Sezon" },
        ),
        "Kompakt Düzen" => (
            if has_series_years { "{title} ({series_years})" } else { "{title}" },
            if has_season_years { "{season} ({season_years})" } else { "{season}" },
        ),
        "Özel şablon" => (&*profile.root_template, &*profile.season_template),
        "Yalnız dizi" | "Yalnız sezon" | "Dizi ve sezon" => {
            let series = profile.include_series_folder.unwrap_or(folder != "Yalnız sezon");
            let season = profile.include_season_folder.unwrap_or(folder != "Yalnız dizi");
            let templates = [
                if series { "{title} ({series_years})" } else { "" },
                if season { "{title} {season} ({season_years})" } else { "" },
            ];
            return build_folders(&mut values, templates);
        }
        _ => return Err(PreviewError::UnsupportedFolder),
    };
    let include_series = profile.include_series_folder.unwrap_or(!series.is_empty());
    let include_season = folder != SINGLE
        && profile.include_season_folder.unwrap_or(!season_folder.is_empty());
    if season == 0 && !profile.special_template.is_empty() {
        season_folder = &profile.special_template;
    }
    if !include_series {
        series = "";
    }
    if !include_season {
        season_folder = "";
    }
    if folder == "Özel şablon" && (include_series || include_season)
        && series.is_empty() && season_folder.is_empty()
    {
        return Err(PreviewError::InvalidTemplate);
    }
    if folder == SINGLE && include_series && !has_series_years {
        let first = text(&values, "start_year");
        let year = if first.is_empty() { text(&values, "year") } else { first };
        let year = year.trim_matches(python_space).to_owned();
        if !year.is_empty() {
            year_range(&year, &year)?;
            values.insert("year".into(), year);
        }
    }
    let series_with_res: String;
    if folder != "Özel şablon"
        && include_series
        && !series.is_empty()
        && profile.include_root_resolution
        && !text(&values, "resolution").is_empty()
    {
        series_with_res = format!("{series} [{{resolution}}]");
        series = &series_with_res;
    }
    build_folders(&mut values, [series, season_folder])
}

fn build_folders(
    values: &mut BTreeMap<String, String>,
    templates: [&str; 2],
) -> Result<Vec<String>, PreviewError> {
    let season = episode_number(text(values, "season"), 99)?;
    values.insert("season".into(), format!("S{season:02}"));
    values.insert("season_number".into(), format!("{season:02}"));
    values.insert("season_int".into(), format!("{season}"));
    for (field, first, last) in [
        ("series_years", "start_year", "end_year"),
        ("season_years", "season_first", "season_last"),
    ] {
        if templates.iter().any(|template| template.contains(&format!("{{{field}}}"))) {
            let range = year_range(text(values, first), text(values, last))?;
            values.insert(field.into(), range);
        }
    }
    templates.into_iter().filter_map(|template| render_folder(template, values).transpose()).collect()
}

/// Computes the profile target without reading or writing files.
pub fn preview_target(
    source: &Path,
    metadata: &BTreeMap<String, String>,
    profile: &PreviewProfile,
    kind: NamingKind,
) -> Result<PathBuf, PreviewError> {
    let mut unique = HashSet::new();
    if profile.fields.is_empty()
        || profile
            .fields
            .iter()
            .any(|field| !FIELDS.contains(&field.as_str()) || !unique.insert(field.as_str()))
        || (unique.contains("episode")
            && (unique.contains("season_code") || unique.contains("episode_code")))
    {
        return Err(PreviewError::InvalidFields);
    }
    let separator = profile.separator.as_str();
    let group_separator = match profile.group_separator.as_deref().unwrap_or("-") {
        "Bileşen ayırıcısı" => separator,
        value @ ("-" | "." | "∕" | "∖") => value,
        _ => return Err(PreviewError::InvalidSeparator),
    };
    if !matches!(separator, "." | " " | " - " | "_" | "-" | "∕" | "∖") {
        return Err(PreviewError::InvalidSeparator);
    }
    let mut values = metadata.clone();
    if text(metadata, "title").trim_matches(python_space).is_empty() {
        return Err(PreviewError::MissingTitle);
    }
    for field in ["title", "episode_title"] {
        let value = text(metadata, field);
        if !value.trim_matches(python_space).is_empty() {
            values.insert(field.to_owned(), metadata_name(value)?);
        }
    }
    let folder_values = values.clone();
    match kind {
        NamingKind::Dizi => {
            let season = episode_number(text(metadata, "season"), 99)?;
            let number = episode_number(text(metadata, "number"), 999)?;
            let mut code = format!("E{number:02}");
            let last = text(metadata, "number_last").trim_matches(python_space);
            if !last.is_empty() {
                let last = episode_number(last, 999)?;
                if last <= number {
                    return Err(PreviewError::InvalidEpisode);
                }
                code.push_str(&format!("-E{last:02}"));
            }
            let season = format!("S{season:02}");
            values.insert("episode".into(), format!("{season}{code}"));
            values.insert("season_code".into(), season);
            values.insert("episode_code".into(), code);
        }
        NamingKind::Film => {
            for field in ["episode", "season_code", "episode_code", "episode_title"] {
                values.remove(field);
            }
        }
    }
    let year = text(metadata, "year");
    if profile.year_parentheses && !year.is_empty() {
        values.insert("year".into(), format!("({year})"));
    }
    let codec = codec_label(text(metadata, "codec"))
        .split(python_space)
        .filter(|part| !part.is_empty())
        .collect::<Vec<_>>()
        .join(separator);
    values.insert("codec".into(), codec);

    let mut filename = String::new();
    for field in &profile.fields {
        let value = text(&values, field).trim_matches(python_space);
        if value.is_empty() {
            continue;
        }
        if !filename.is_empty() {
            filename.push_str(if field == "group" { group_separator } else { separator });
        }
        if matches!(separator, "." | "_") {
            filename.push_str(&value.replace(' ', separator));
        } else {
            filename.push_str(value);
        }
    }
    if filename.is_empty() {
        return Err(PreviewError::EmptyFilename);
    }
    if let Some(extension) = source.extension() {
        let extension = extension.to_str().ok_or(PreviewError::UnsafeFilename)?;
        if !extension.is_empty() {
            filename.push('.');
            filename.push_str(extension);
        }
    }
    let filename = component(&filename)?;
    let mut target = source.parent().unwrap_or_else(|| Path::new("")).to_owned();
    for folder in preview_folders(profile, kind, folder_values)? {
        target.push(folder);
    }
    Ok(target.join(filename))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[derive(serde::Deserialize)]
    struct Case {
        kind: NamingKind,
        source: String,
        metadata: BTreeMap<String, String>,
        profile: PreviewProfile,
        expected: Option<PathBuf>,
    }

    #[test]
    fn preview_matches_legacy_target_paths() {
        let cases: Vec<Case> = serde_json::from_str(include_str!(
            "../../../contracts/v1/naming_target_preview.fixture.json"
        ))
        .unwrap();
        for case in cases {
            let result = preview_target(
                Path::new(&case.source),
                &case.metadata,
                &case.profile,
                case.kind,
            );
            assert_eq!(result.ok(), case.expected, "{:?}", case.source);
        }
    }
}
