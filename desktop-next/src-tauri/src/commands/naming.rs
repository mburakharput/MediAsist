use crate::{
    contracts::{AppError, ErrorCode},
    file_safety::windows_relative_path,
    naming::{NamingKind, PreviewProfile, filename_metadata, preview_target},
};
use std::{collections::HashMap, path::Path};

#[derive(Clone, Copy, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum BuiltinNamingProfile {
    SeriesCompact,
    Movie,
}

#[derive(Clone, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct CustomNamingProfile {
    pub kind: String,
    pub separator: String,
    pub folder: String,
    pub year_parentheses: bool,
    pub fields: Option<Vec<String>>,
    pub group_separator: Option<String>,
    pub include_series_folder: Option<bool>,
    pub include_season_folder: Option<bool>,
    #[serde(default)]
    pub include_root_year: Option<bool>,
    #[serde(default)]
    pub include_root_resolution: Option<bool>,
    #[serde(default)]
    pub include_season_year: Option<bool>,
    pub series_first_year: Option<String>,
    pub series_last_year: Option<String>,
    pub season_first_year: Option<String>,
    pub season_last_year: Option<String>,
    #[serde(default)]
    pub season_year_map: Option<HashMap<String, [String; 2]>>,
    #[serde(default)]
    pub root_template: Option<String>,
    #[serde(default)]
    pub season_template: Option<String>,
    #[serde(default)]
    pub fallback_fields: Option<HashMap<String, String>>,
    #[serde(default)]
    pub country_folders: Option<HashMap<String, String>>,
    #[serde(default)]
    pub episode_titles: Option<HashMap<String, String>>,
    #[serde(default)]
    pub title_override: Option<String>,
}

#[derive(Clone, serde::Deserialize)]
#[serde(untagged)]
pub enum DevelopmentProfile {
    Builtin(BuiltinNamingProfile),
    Custom(CustomNamingProfile),
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct NamingPreview {
    schema_version: u8,
    target: String,
}

fn invalid(message: &str) -> AppError {
    AppError {
        code: ErrorCode::InvalidInput,
        message: message.to_owned(),
        retryable: false,
    }
}

#[tauri::command]
pub fn preview_development_name(
    filename: String,
    profile: DevelopmentProfile,
) -> Result<NamingPreview, AppError> {
    preview_development_name_with_probed(filename, profile, None)
}

pub(crate) fn preview_development_name_with_probed(
    filename: String,
    profile: DevelopmentProfile,
    probed: Option<&std::collections::BTreeMap<String, String>>,
) -> Result<NamingPreview, AppError> {
    if filename.chars().count() > 240
        || filename.contains(['/', '\\'])
        || windows_relative_path(&filename).is_err()
    {
        return Err(invalid("Geçerli bir dosya adı girin."));
    }
    let (kind, separator, folder, year_parentheses, fields, group_separator): (_, &str, &str, bool, Vec<String>, Option<String>) =
        match &profile {
            DevelopmentProfile::Builtin(BuiltinNamingProfile::SeriesCompact) => (
                NamingKind::Dizi,
                ".",
                "Kompakt Düzen",
                false,
                ["title", "episode", "episode_title", "resolution", "bit", "source", "channels", "codec", "group"]
                    .into_iter().map(str::to_owned).collect(),
                None,
            ),
            DevelopmentProfile::Builtin(BuiltinNamingProfile::Movie) => (
                NamingKind::Film,
                ".",
                "Klasörleme yok",
                true,
                ["title", "year", "resolution", "bit", "source", "channels", "codec", "group"]
                    .into_iter().map(str::to_owned).collect(),
                None,
            ),
            DevelopmentProfile::Custom(custom) => {
                let k = match custom.kind.as_str() {
                    "Dizi" | "Mini Dizi" | "Belgesel" | "Animasyon" | "series" | "mini" => NamingKind::Dizi,
                    "Film" | "movie" => NamingKind::Film,
                    _ => return Err(invalid("Geçersiz yapım türü.")),
                };
                let sep = match custom.separator.as_str() {
                    "." | " " | "_" | "-" | " - " | "∕" | "∖" => custom.separator.as_str(),
                    _ => return Err(invalid("Geçersiz ayırıcı.")),
                };
                let fld = match custom.folder.as_str() {
                    "Kompakt Düzen" | "Sezon Klasörü" | "Klasörleme yok" | "Film Klasörü"
                    | "Film Klasörü (Yılsız)" | "Film Klasörü + Çözünürlük"
                    | "Mini dizi / tek sezon / belgesel" | "Mini dizi (Yılsız)"
                    | "Dizi Adı S01" | "S01 - Yapım Adı" | "Yapım Adı - 1. Sezon"
                    | "Türkçe Klasörleme" | "Türkçe Sıralı" | "Standart Sezon Düzeni" | "Özel Arşiv Formatım"
                    | "Özel şablon" => {
                        custom.folder.as_str()
                    }
                    _ => return Err(invalid("Geçersiz klasör düzeni.")),
                };
                let allowed: &[&str] = &["title", "episode", "episode_title", "year", "resolution", "bit", "source", "channels", "codec", "group"];
                let flds: Vec<String> = match &custom.fields {
                    Some(list) if !list.is_empty() && list.iter().all(|f| allowed.contains(&f.as_str())) => list.clone(),
                    Some(_) => return Err(invalid("Geçersiz dosya adı bileşen listesi.")),
                    None => match k {
                        NamingKind::Dizi => ["title", "episode", "episode_title", "resolution", "bit", "source", "channels", "codec", "group"]
                            .into_iter().map(str::to_owned).collect(),
                        NamingKind::Film => ["title", "year", "resolution", "bit", "source", "channels", "codec", "group"]
                            .into_iter().map(str::to_owned).collect(),
                    },
                };
                let grp_sep = match custom.group_separator.as_deref() {
                    None | Some("") | Some("Bileşen ayırıcısı") => None,
                    Some("-") => Some("-".to_owned()),
                    Some(".") => Some(".".to_owned()),
                    Some(_) => return Err(invalid("Geçersiz yayıncı öncesi ayırıcı.")),
                };
                (k, sep, fld, custom.year_parentheses, flds, grp_sep)
            }
        };
    let (include_series_folder, include_season_folder, include_root_year, include_root_resolution) = match &profile {
        DevelopmentProfile::Custom(custom) => (
            custom.include_series_folder,
            if matches!(kind, NamingKind::Dizi) { custom.include_season_folder } else { None },
            custom.include_root_year,
            custom.include_root_resolution.unwrap_or(false),
        ),
        _ => (None, None, None, false),
    };
    let folder = if folder == "Sezon Klasörü" && matches!(kind, NamingKind::Dizi) {
        "Kompakt Düzen"
    } else {
        folder
    };
    let include_series_folder = if matches!(&profile, DevelopmentProfile::Custom(custom) if custom.folder == "Sezon Klasörü") {
        include_series_folder.or(Some(false))
    } else {
        include_series_folder
    };
    let folder = if (matches!(kind, NamingKind::Film) && include_series_folder == Some(false))
        || (include_series_folder == Some(false) && include_season_folder == Some(false))
    {
        "Klasörleme yok"
    } else {
        folder
    };
    let (root_template, season_template) = match &profile {
        DevelopmentProfile::Custom(custom) => (
            custom.root_template.clone().unwrap_or_default(),
            custom.season_template.clone().unwrap_or_default(),
        ),
        _ => (String::new(), String::new()),
    };
    let preview = PreviewProfile {
        fields,
        separator: separator.into(),
        folder: folder.into(),
        group_separator,
        year_parentheses,
        include_series_folder,
        include_season_folder,
        root_template,
        season_template,
        special_template: String::new(),
        include_root_year,
        include_root_resolution,
    };
    let source = Path::new(&filename);
    let mut metadata = filename_metadata(source, kind)
        .map_err(|_| invalid("Dosya adı ayrıştırılamadı."))?;
    if let DevelopmentProfile::Custom(custom) = &profile
        && let Some(override_title) = custom.title_override.as_deref().map(str::trim).filter(|t| !t.is_empty())
    {
        metadata.insert("title".to_owned(), override_title.to_owned());
    }
    if let Some(extra) = probed {
        if matches!(kind, NamingKind::Dizi)
            && let Some(title) = extra.get("episode_title").filter(|title| !title.trim().is_empty())
        {
            metadata.insert("episode_title".to_owned(), title.trim().to_owned());
        }
        for key in ["resolution", "bit", "channels", "codec", "source"] {
            if let Some(val) = extra.get(key)
                && !val.trim().is_empty()
                && metadata.get(key).map(|s| s.trim().is_empty()).unwrap_or(true)
            {
                let v = if key == "codec" {
                    crate::naming::codec_label(val).to_owned()
                } else {
                    val.trim().to_owned()
                };
                metadata.insert(key.to_owned(), v);
            }
        }
    }
    if let DevelopmentProfile::Custom(custom) = &profile
        && let Some(fallbacks) = &custom.fallback_fields
    {
        const ALLOWED_FALLBACKS: &[&str] = &["source", "group", "year", "resolution", "bit", "channels", "codec"];
        for (key, val) in fallbacks {
            let trimmed = val.trim();
            if ALLOWED_FALLBACKS.contains(&key.as_str())
                && !trimmed.is_empty()
                && metadata.get(key).map(|s| s.trim().is_empty()).unwrap_or(true)
            {
                metadata.insert(key.clone(), trimmed.to_owned());
            }
        }
    }
    if matches!(kind, NamingKind::Film)
        && let DevelopmentProfile::Custom(custom) = &profile
        && let Some(year) = custom.series_first_year.as_deref().map(str::trim).filter(|year| !year.is_empty())
    {
        let (year, _) = archive_years(Some(year), None, "Film")?;
        metadata.insert("year".into(), year);
    }
    if let DevelopmentProfile::Custom(custom) = &profile
        && matches!(kind, NamingKind::Dizi)
        && folder != "Klasörleme yok"
    {
        if include_series_folder.unwrap_or(true) && custom.include_root_year.unwrap_or(true) {
            let has_any = custom.series_first_year.as_deref().is_some_and(|s| !s.trim().is_empty())
                || custom.series_last_year.as_deref().is_some_and(|s| !s.trim().is_empty());
            if has_any {
                let (first, last) = archive_years(
                    custom.series_first_year.as_deref(),
                    custom.series_last_year.as_deref(),
                    "Dizi",
                )?;
                metadata.insert("start_year".into(), first);
                metadata.insert("end_year".into(), last);
                metadata.insert("append_folder_years".into(), "1".into());
            }
        }
        if include_season_folder.unwrap_or(true) && custom.include_season_year.unwrap_or(true) {
            let ep_season_key = metadata
                .get("season")
                .and_then(|s| s.trim().parse::<u32>().ok())
                .map(|n| n.to_string());
            let mapped = ep_season_key
                .as_deref()
                .and_then(|k| custom.season_year_map.as_ref()?.get(k));
            let (raw_first, raw_last) = if let Some([f, l]) = mapped {
                (Some(f.as_str()), Some(l.as_str()))
            } else {
                (custom.season_first_year.as_deref(), custom.season_last_year.as_deref())
            };
            let has_any = raw_first.is_some_and(|s| !s.trim().is_empty())
                || raw_last.is_some_and(|s| !s.trim().is_empty());
            if has_any {
                let (first, last) = archive_years(raw_first, raw_last, "Sezon")?;
                metadata.insert("season_first".into(), first);
                metadata.insert("season_last".into(), last);
                metadata.insert("append_folder_years".into(), "1".into());
            }
        }
    } else if folder == "Özel Arşiv Formatım" {
        return Err(invalid("Özel arşiv formatı için Dizi türünü seçin."));
    }
    let target = preview_target(source, &metadata, &preview, kind)
        .map_err(|_| invalid("Seçili profil için hedef ad oluşturulamadı."))?;
    let target = target.to_str().ok_or_else(|| invalid("Hedef ad okunamadı."))?;
    Ok(NamingPreview {
        schema_version: 1,
        target: target.replace('\\', "/"),
    })
}

fn archive_years(first: Option<&str>, last: Option<&str>, label: &str) -> Result<(String, String), AppError> {
    let first = first.unwrap_or("").trim();
    let last_raw = last.map(str::trim).filter(|value| !value.is_empty()).unwrap_or(first);
    let parse = |value: &str| value.parse::<u16>().ok()
        .filter(|year| value.len() == 4 && value.bytes().all(|byte| byte.is_ascii_digit())
            && (1000..=9999).contains(year));
    if matches!(last_raw, "–" | "—" | "-") {
        return match parse(first) {
            Some(_) => Ok((first.to_owned(), "–".to_owned())),
            None => Err(invalid(&format!("{label} başlangıç yılı geçersiz."))),
        };
    }
    match (parse(first), parse(last_raw)) {
        (Some(start), Some(end)) if start <= end => Ok((first.to_owned(), last_raw.to_owned())),
        _ => Err(invalid(&format!("{label} yıl aralığı geçersiz. Başlangıç ve bitiş sırasını kontrol edin."))),
    }
}

#[cfg(windows)]
pub mod rename;
#[cfg(windows)]
pub mod transfer;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn special_archive_profile_builds_year_folders_and_rejects_reversed_ranges() {
        let profile: DevelopmentProfile = serde_json::from_value(serde_json::json!({
            "kind": "Dizi", "separator": ".", "folder": "Özel Arşiv Formatım",
            "yearParentheses": false, "seriesFirstYear": "2018", "seriesLastYear": "2023",
            "seasonFirstYear": "2018", "seasonLastYear": "2019"
        })).unwrap();
        let filename = "Ornek.S01E01.mkv";
        let target = preview_development_name(filename.into(), profile.clone()).unwrap().target;
        assert!(target.starts_with("Ornek (2018–2023)/Ornek S01 (2018–2019)/"), "{target}");

        let DevelopmentProfile::Custom(mut custom) = profile else { unreachable!() };
        custom.season_last_year = Some("2017".into());
        assert!(preview_development_name(filename.into(), DevelopmentProfile::Custom(custom)).is_err());
    }

    #[test]
    fn title_based_season_styles_use_the_imported_title_and_season_year() {
        for kind in ["Dizi", "Mini Dizi", "Belgesel", "Animasyon"] {
            for (style, expected) in [
                ("S01 - Yapım Adı", "S02 - Panchayat (2022)"),
                ("Yapım Adı - 1. Sezon", "Panchayat - 2. Sezon (2022)"),
            ] {
                let profile = serde_json::from_value(serde_json::json!({
                    "kind": kind, "separator": ".", "folder": style, "yearParentheses": false,
                    "includeSeasonFolder": true, "includeSeasonYear": true,
                    "seasonFirstYear": "2022", "seasonLastYear": "2022"
                })).unwrap();
                let applied = [("episode_title".to_owned(), "New Episode".to_owned())].into_iter().collect();
                let plan = preview_development_name_with_probed("Panchayat.S02E01.Naach.mkv".into(), profile, Some(&applied)).unwrap();
                assert!(plan.target.ends_with("Panchayat.S02E01.New.Episode.mkv"), "{}", plan.target);
                assert_eq!(plan.target.split('/').nth(1), Some(expected));
            }
        }
    }

    #[test]
    fn all_media_kinds_and_folder_layouts_work_and_probed_tech_respects_order() {
        let series_folders = [
            "Dizi Adı S01",
            "Özel Arşiv Formatım",
            "Türkçe Klasörleme",
            "Standart Sezon Düzeni",
            "Kompakt Düzen",
            "Sezon Klasörü",
            "Mini dizi / tek sezon / belgesel",
            "Özel şablon",
            "Klasörleme yok",
        ];
        for folder in series_folders {
            let profile: DevelopmentProfile = serde_json::from_value(serde_json::json!({
                "kind": "Dizi",
                "separator": ".",
                "folder": folder,
                "yearParentheses": false,
                "rootTemplate": if folder == "Özel şablon" { "{title}" } else { "" },
                "seasonTemplate": if folder == "Özel şablon" { "{title} {season}" } else { "" },
            })).unwrap();
            let res = preview_development_name("Panchayat.S02E01.Naach.720p.x265-PSA.mkv".into(), profile);
            assert!(res.is_ok(), "Dizi + {folder} failed: {:?}", res.err());
        }

        let mini_folders = [
            "Mini dizi / tek sezon / belgesel",
            "Mini dizi (Yılsız)",
            "Dizi Adı S01",
            "Türkçe Klasörleme",
            "Özel şablon",
            "Klasörleme yok",
        ];
        for folder in mini_folders {
            let profile: DevelopmentProfile = serde_json::from_value(serde_json::json!({
                "kind": "Mini Dizi",
                "separator": ".",
                "folder": folder,
                "yearParentheses": false,
                "rootTemplate": if folder == "Özel şablon" { "{title}" } else { "" },
                "seasonTemplate": if folder == "Özel şablon" { "{title} {season}" } else { "" },
            })).unwrap();
            let res = preview_development_name("Chernobyl.S01E01.1080p.mkv".into(), profile);
            assert!(res.is_ok(), "Mini Dizi + {folder} failed: {:?}", res.err());
        }

        let film_folders = [
            "Film Klasörü",
            "Film Klasörü (Yılsız)",
            "Film Klasörü + Çözünürlük",
            "Özel şablon",
            "Klasörleme yok",
        ];
        for folder in film_folders {
            let profile: DevelopmentProfile = serde_json::from_value(serde_json::json!({
                "kind": "Film",
                "separator": ".",
                "folder": folder,
                "yearParentheses": false,
                "rootTemplate": if folder == "Özel şablon" { "{title}" } else { "" },
            })).unwrap();
            let res = preview_development_name("Inception.2010.1080p.BluRay.x265-PSA.mkv".into(), profile);
            assert!(res.is_ok(), "Film + {folder} failed: {:?}", res.err());
        }

        // Probed tech fields (resolution, bit, codec) inserted in exact user component order
        let profile: DevelopmentProfile = serde_json::from_value(serde_json::json!({
            "kind": "Dizi",
            "separator": ".",
            "folder": "Klasörleme yok",
            "yearParentheses": false,
            "fields": ["title", "episode", "resolution", "bit", "codec", "group"]
        })).unwrap();
        let mut probed = std::collections::BTreeMap::new();
        probed.insert("resolution".into(), "1080p".into());
        probed.insert("bit".into(), "10bit".into());
        probed.insert("codec".into(), "HEVC".into());
        let out = preview_development_name_with_probed("Show.S01E01-PSA.mkv".into(), profile, Some(&probed)).unwrap();
        assert_eq!(out.target, "Show.S01E01.1080p.10bit.HEVC-PSA.mkv");
    }
}
