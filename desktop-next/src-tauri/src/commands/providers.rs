use super::archive::DevelopmentArchive;
use crate::{
    archive::{EpisodeCoverage, find_series, media_inventory,
        providers::{ArchiveLookup, CacheError, CacheUpdate, CachedLookup, CachedLookupError,
            native_cached_lookup, update_cache}},
    contracts::{AppError, ErrorCode},
};
use std::{
    path::PathBuf,
    sync::atomic::AtomicBool,
    time::{SystemTime, UNIX_EPOCH},
};
use tauri::State;

pub struct DevelopmentProviders {
    pub settings: Option<PathBuf>,
    pub omdb_key: Option<String>,
}

#[cfg(not(test))]
impl DevelopmentProviders {
    pub fn from_environment() -> Self {
        Self {
            settings: std::env::var_os("MEDIASIST_DEV_SETTINGS_ROOT")
                .map(PathBuf::from)
                .filter(|path| path.is_absolute()),
            omdb_key: std::env::var("MEDIASIST_DEV_OMDB_KEY").ok(),
        }
    }
}

fn error(code: ErrorCode, message: &str, retryable: bool) -> AppError {
    AppError { code, message: message.to_owned(), retryable }
}

fn settings(state: &DevelopmentProviders) -> Result<PathBuf, AppError> {
    state.settings.clone().ok_or_else(|| error(
        ErrorCode::InvalidInput, "Geliştirme arşiv ayarları yapılandırılmadı.", false,
    ))
}

fn lookup_key(title: &str, year: &str, series: bool) -> Result<String, AppError> {
    if title.trim().is_empty()
        || title.chars().count() > 512
        || (!year.is_empty() && (year.len() != 4 || !year.bytes().all(|byte| byte.is_ascii_digit())))
    {
        return Err(error(ErrorCode::InvalidInput, "Başlığı ve varsa dört haneli yılı girin.", false));
    }
    let kind = if series { "Dizi" } else { "Film" };
    Ok(format!("development|{kind}|{year}|{}", title.trim()))
}

fn cache_error(cause: CacheError) -> AppError {
    match cause {
        CacheError::Busy | CacheError::Superseded => error(
            ErrorCode::Conflict, "Arşiv kaydı değişti. Aramayı yeniden deneyin.", true,
        ),
        CacheError::Cancelled => error(ErrorCode::Cancelled, "Arama iptal edildi.", false),
        _ => error(ErrorCode::Io, "Arşiv önbelleği kullanılamadı.", false),
    }
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ProviderSummary {
    schema_version: u8,
    tvmaze_status: String,
    matched_title: String,
    imdb_status: String,
    imdb_rating: String,
    episodes: usize,
    candidates: Vec<Candidate>,
    warnings: usize,
    coverage: Option<CoverageSummary>,
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
struct CoverageSummary {
    expected: usize,
    missing_count: usize,
    missing: Vec<String>,
}

impl From<EpisodeCoverage> for CoverageSummary {
    fn from(coverage: EpisodeCoverage) -> Self {
        Self {
            expected: coverage.expected,
            missing_count: coverage.missing.len(),
            missing: coverage.missing.into_iter().take(20)
                .map(|episode| format!("S{:02}E{:02}", episode.season, episode.number))
                .collect(),
        }
    }
}
#[derive(serde::Serialize)]
struct Candidate {
    id: u32,
    name: String,
    premiered: String,
}

impl From<CachedLookup> for ProviderSummary {
    fn from(result: CachedLookup) -> Self {
        let tvmaze = &result.tvmaze;
        let omdb = &result.omdb;
        let candidates = tvmaze["candidates"].as_array().into_iter().flatten()
            .filter_map(|candidate| {
                let id = u32::try_from(candidate["id"].as_u64()?).ok()?;
                if !(1..=i32::MAX as u32).contains(&id) {
                    return None;
                }
                Some(Candidate {
                    id,
                    name: candidate["name"].as_str()?.chars().take(512).collect(),
                    premiered: candidate["premiered"].as_str().unwrap_or("").chars().take(10).collect(),
                })
            }).take(20).collect();
        Self {
            schema_version: 1,
            tvmaze_status: tvmaze["match_status"].as_str().unwrap_or("").to_owned(),
            matched_title: tvmaze["matched_title"].as_str().unwrap_or("").chars().take(512).collect(),
            imdb_status: omdb["imdb_status"].as_str().unwrap_or("").chars().take(512).collect(),
            imdb_rating: omdb["imdb_rating"].as_str().map(str::to_owned)
                .or_else(|| omdb["imdb_rating"].as_number().map(ToString::to_string)).unwrap_or_default(),
            episodes: tvmaze["episodes"].as_array().map_or(0, Vec::len),
            candidates,
            warnings: result.warnings.len(),
            coverage: None,
        }
    }
}

#[tauri::command]
pub async fn lookup_development_archive(
    providers: State<'_, DevelopmentProviders>,
    archive: State<'_, DevelopmentArchive>,
    title: String,
    year: String,
    series: bool,
) -> Result<ProviderSummary, AppError> {
    let key = lookup_key(&title, &year, series)?;
    let root = settings(&providers)?;
    let omdb_key = providers.omdb_key.clone();
    let archive_root = archive.0.clone();
    let now = SystemTime::now().duration_since(UNIX_EPOCH)
        .map_err(|_| error(ErrorCode::Internal, "Sistem saati okunamadı.", false))?.as_secs_f64();
    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        let result = native_cached_lookup(
            &root,
            ArchiveLookup { key: &key, title: title.trim(), year: &year, series,
                omdb_key: omdb_key.as_deref(), now, force_refresh: false },
            &cancel,
        ).map_err(|cause| match cause {
            CachedLookupError::Cancelled => error(ErrorCode::Cancelled, "Arama iptal edildi.", false),
            CachedLookupError::Cache(cause) => cache_error(cause),
        })?;
        let coverage = if series && result.tvmaze["match_status"] == "Eşleşti" {
            archive_root.as_deref().and_then(|root| media_inventory(root, &cancel).ok())
                .and_then(|inventory| {
                    let today = chrono::Local::now().format("%Y-%m-%d").to_string();
                    find_series(&inventory, title.trim(), &year)?.coverage(&result.tvmaze, &today)
                })
        } else {
            None
        };
        let mut summary = ProviderSummary::from(result);
        summary.coverage = coverage.map(CoverageSummary::from);
        Ok(summary)
    }).await.map_err(|_| error(ErrorCode::Internal, "Arama tamamlanamadı.", false))?
}

#[tauri::command]
pub async fn select_development_show(
    providers: State<'_, DevelopmentProviders>,
    title: String,
    year: String,
    show_id: u32,
) -> Result<(), AppError> {
    let key = lookup_key(&title, &year, true)?;
    if !(1..=i32::MAX as u32).contains(&show_id) {
        return Err(error(ErrorCode::InvalidInput, "Geçersiz dizi seçimi.", false));
    }
    let root = settings(&providers)?;
    tauri::async_runtime::spawn_blocking(move || {
        update_cache(&root, &key, CacheUpdate::SelectCandidate { show_id }, &AtomicBool::new(false))
            .map_err(cache_error)
    }).await.map_err(|_| error(ErrorCode::Internal, "Dizi seçimi kaydedilemedi.", false))?
}
