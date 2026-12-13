use super::{CacheError, CacheUpdate, load_cache, refresh_omdb, refresh_tvmaze, update_cache};
#[derive(Debug)]
enum ProviderError { Cancelled, Timeout, Protocol }

struct TvmazeQuery<'a> {
    title: &'a str,
    year: &'a str,
    show_id: Option<u32>,
}

struct OmdbQuery<'a> {
    title: &'a str,
    year: &'a str,
    series: bool,
    imdb_id: Option<&'a str>,
    api_key: &'a str,
}
use serde_json::{Value, json};
use std::{
    path::Path,
    sync::atomic::{AtomicBool, Ordering},
};

pub struct ArchiveLookup<'a> {
    pub key: &'a str,
    pub title: &'a str,
    pub year: &'a str,
    pub series: bool,
    pub omdb_key: Option<&'a str>,
    pub now: f64,
    pub force_refresh: bool,
}

#[derive(Debug, PartialEq, Eq)]
pub enum LookupWarning {
    TvmazeUnavailable,
    OmdbUnavailable,
}

#[derive(Debug)]
pub struct CachedLookup {
    pub tvmaze: Value,
    pub omdb: Value,
    pub warnings: Vec<LookupWarning>,
}

#[derive(Debug)]
pub enum CachedLookupError {
    Cancelled,
    Cache(CacheError),
}

#[cfg(any(windows, test))]
fn series_title_words(title: &str) -> Vec<String> {
    let mut words = title.split(|ch: char| !ch.is_alphanumeric())
        .filter(|word| !word.is_empty() && !word.eq_ignore_ascii_case("and"))
        .map(str::to_lowercase)
        .collect::<Vec<_>>();
    if words.len() > 1 && words[0] == "the" {
        words.remove(0);
    }
    words
}

#[cfg(any(windows, test))]
fn series_title_match_rank(query: &str, candidate: &str) -> u8 {
    let left = series_title_words(query);
    let right = series_title_words(candidate);
    if left.is_empty() || right.is_empty() {
        return 0;
    }
    if left.concat() == right.concat() {
        return 2;
    }
    let shared = left.iter().zip(&right).take_while(|(a, b)| a == b).count();
    if shared < 2 {
        return 0;
    }
    let acronym_matches = |short: &[String], expanded: &[String]| {
        let short = short.concat();
        expanded.len() >= 2 && short.len() >= 2 && short.len() <= 6
            && short.bytes().all(|byte| byte.is_ascii_alphabetic())
            && (short.len() == expanded.len())
            && expanded.iter().filter_map(|word| word.chars().next()).collect::<String>() == short
    };
    u8::from(acronym_matches(&left[shared..], &right[shared..])
        || acronym_matches(&right[shared..], &left[shared..]))
}

#[cfg(windows)]
fn native_tvmaze_fetch(query: TvmazeQuery<'_>, cancel: &AtomicBool) -> Result<Value, ProviderError> {
    use super::{ShowSelection, select_tvmaze_show, tvmaze_record};
    use crate::winhttp::{https_get, url_encode_component};

    if cancel.load(Ordering::Relaxed) {
        return Err(ProviderError::Cancelled);
    }
    let allowed = &["api.tvmaze.com"];
    let headers = &[("Accept", "application/json")];

    let fetch_json = |url: &str| -> Result<Value, ProviderError> {
        let resp = https_get(url, allowed, headers, 20_000, 4 * 1024 * 1024)
            .map_err(|_| ProviderError::Timeout)?;
        if resp.status != 200 {
            return Err(ProviderError::Protocol);
        }
        serde_json::from_slice(&resp.body).map_err(|_| ProviderError::Protocol)
    };

    if let Some(id) = query.show_id {
        let show = fetch_json(&format!("https://api.tvmaze.com/shows/{id}"))?;
        if cancel.load(Ordering::Relaxed) {
            return Err(ProviderError::Cancelled);
        }
        let episodes_val = fetch_json(&format!("https://api.tvmaze.com/shows/{id}/episodes?specials=1"))?;
        let episodes = episodes_val.as_array().ok_or(ProviderError::Protocol)?;
        return tvmaze_record(&show, query.title, episodes)
            .map_err(|_| ProviderError::Protocol);
    }

    let search = |title: &str| {
        let encoded = url_encode_component(title);
        fetch_json(&format!("https://api.tvmaze.com/search/shows?q={encoded}"))
    };
    let rank_hits = |hits: &Value| -> Result<(u8, Vec<Value>), ProviderError> {
        let hits = hits.as_array().ok_or(ProviderError::Protocol)?;
        let mut best = 0;
        let mut selected = Vec::new();
        for item in hits {
            let show = &item["show"];
            if !show.is_object() || show["id"].as_u64().is_none() {
                continue;
            }
            let rank = series_title_match_rank(query.title, show["name"].as_str().unwrap_or(""));
            if rank > best {
                selected.clear();
                best = rank;
            }
            if rank == best {
                selected.push(show.clone());
            }
        }
        Ok((best, selected))
    };
    let (mut rank, mut pool) = rank_hits(&search(query.title.trim())?)?;
    let words = series_title_words(query.title);
    if rank == 0
        && let Some((suffix, prefix)) = words.split_last()
        && prefix.len() >= 2 && (2..=6).contains(&suffix.len())
        && suffix.bytes().all(|byte| byte.is_ascii_alphabetic())
        && let Ok(wider) = search(&prefix.join(" ")).and_then(|hits| rank_hits(&hits))
        && wider.0 > rank
    {
        (rank, pool) = wider;
    }
    match select_tvmaze_show(&pool, query.year) {
        ShowSelection::Matched(show) if rank > 0 => {
            let id = show["id"].as_u64().ok_or(ProviderError::Protocol)?;
            if cancel.load(Ordering::Relaxed) {
                return Err(ProviderError::Cancelled);
            }
            let episodes_val =
                fetch_json(&format!("https://api.tvmaze.com/shows/{id}/episodes?specials=1"))?;
            let episodes = episodes_val.as_array().ok_or(ProviderError::Protocol)?;
            tvmaze_record(show, query.title, episodes)
                .map_err(|_| ProviderError::Protocol)
        }
        ShowSelection::Matched(show) => Ok(json!({
            "match_status": "Eşleşme gerekli",
            "episodes": [],
            "candidates": [{
                "id": show["id"],
                "name": show["name"].as_str().unwrap_or(""),
                "premiered": show["premiered"].as_str().unwrap_or(""),
            }],
        })),
        ShowSelection::NeedsSelection(shows) => {
            let cands: Vec<Value> = shows
                .into_iter()
                .take(20)
                .map(|s| {
                    json!({
                        "id": s["id"],
                        "name": s["name"].as_str().unwrap_or(""),
                        "premiered": s["premiered"].as_str().unwrap_or(""),
                    })
                })
                .collect();
            Ok(json!({
                "match_status": "Eşleşme gerekli",
                "episodes": [],
                "candidates": cands,
            }))
        }
        ShowSelection::NoMatch => Ok(json!({
            "match_status": "Bulunamadı",
            "episodes": [],
            "candidates": [],
        })),
    }
}

#[cfg(windows)]
fn native_omdb_fetch(query: OmdbQuery<'_>, cancel: &AtomicBool) -> Result<Value, ProviderError> {
    use super::omdb_record;
    use crate::winhttp::{https_get, url_encode_component};

    if cancel.load(Ordering::Relaxed) {
        return Err(ProviderError::Cancelled);
    }
    let key_enc = url_encode_component(query.api_key.trim());
    let kind_param = if query.series { "series" } else { "movie" };
    let url = if let Some(imdb_id) = query.imdb_id.filter(|id| id.starts_with("tt")) {
        format!(
            "https://www.omdbapi.com/?i={}&apikey={key_enc}",
            url_encode_component(imdb_id)
        )
    } else {
        let mut u = format!(
            "https://www.omdbapi.com/?t={}&type={kind_param}&apikey={key_enc}",
            url_encode_component(query.title.trim())
        );
        if !query.year.is_empty() {
            u.push_str("&y=");
            u.push_str(&url_encode_component(query.year));
        }
        u
    };

    let resp = https_get(&url, &["www.omdbapi.com"], &[("Accept", "application/json")], 20_000, 1024 * 1024)
        .map_err(|_| ProviderError::Timeout)?;
    if resp.status == 401 || resp.status == 403 {
        return Ok(json!({
            "imdb_status": "OMDb anahtarı geçersiz veya henüz etkinleştirilmedi"
        }));
    }
    if resp.status != 200 {
        return Err(ProviderError::Protocol);
    }
    let parsed: Value = serde_json::from_slice(&resp.body).map_err(|_| ProviderError::Protocol)?;
    let mut record = omdb_record(&parsed);
    let key = query.api_key.trim();
    if !key.is_empty() {
        if let Some(fields) = record.as_object_mut() {
            for value in fields.values_mut() {
                if let Some(text) = value.as_str() {
                    if text.contains(key) { *value = Value::String(text.replace(key, "[redacted]")); }
                }
            }
        }
    }
    Ok(record)
}

#[cfg(windows)]
pub fn native_cached_lookup(
    settings: &Path,
    query: ArchiveLookup<'_>,
    cancel: &AtomicBool,
) -> Result<CachedLookup, CachedLookupError> {
    lookup_with(
        settings,
        query,
        cancel,
        |q| native_tvmaze_fetch(q, cancel),
        |q| native_omdb_fetch(q, cancel),
    )
}

fn lookup_with<'a>(
    settings: &Path,
    query: ArchiveLookup<'a>,
    cancel: &AtomicBool,
    tvmaze: impl FnOnce(TvmazeQuery<'a>) -> Result<Value, ProviderError>,
    omdb: impl FnOnce(OmdbQuery<'_>) -> Result<Value, ProviderError>,
) -> Result<CachedLookup, CachedLookupError> {
    if cancel.load(Ordering::Relaxed) {
        return Err(CachedLookupError::Cancelled);
    }
    if !query.now.is_finite() {
        return Err(CachedLookupError::Cache(CacheError::Invalid));
    }
    let cache = load_cache(settings).map_err(CachedLookupError::Cache)?;
    let entry = cache.get(query.key).unwrap_or(&Value::Null);
    let mut result = CachedLookup {
        tvmaze: if query.series { entry["tvmaze"].clone() } else { json!({"match_status":"Film"}) },
        omdb: entry["imdb"].clone(),
        warnings: Vec::new(),
    };
    if query.series && refresh_tvmaze(entry, query.now, query.force_refresh) {
        let show_id = entry["selected_show_id"].as_u64().and_then(|id| u32::try_from(id).ok());
        match tvmaze(TvmazeQuery { title: query.title, year: query.year, show_id }) {
            Ok(record) => {
                update_cache(settings, query.key, CacheUpdate::Tvmaze {
                    record: &record, fetched_at: query.now, selected_show_id: show_id,
                }, cancel).map_err(CachedLookupError::Cache)?;
                result.tvmaze = record;
            }
            Err(ProviderError::Cancelled) => return Err(CachedLookupError::Cancelled),
            Err(_) => {
                result.warnings.push(LookupWarning::TvmazeUnavailable);
                if result.tvmaze["episodes"].as_array().is_none_or(Vec::is_empty) {
                    if !result.tvmaze.is_object() {
                        result.tvmaze = json!({});
                    }
                    result.tvmaze["match_status"] = json!("Çevrimiçi bilgi alınamadı");
                }
            }
        }
    }
    if cancel.load(Ordering::Relaxed) {
        return Err(CachedLookupError::Cancelled);
    }
    match query.omdb_key.filter(|key| !key.is_empty()) {
        Some(api_key) if refresh_omdb(entry, query.now, query.force_refresh) => {
            match omdb(OmdbQuery {
                title: query.title,
                year: query.year,
                series: query.series,
                imdb_id: result.tvmaze["imdb_id"].as_str(),
                api_key,
            }) {
                Ok(record) => {
                    update_cache(settings, query.key, CacheUpdate::Omdb {
                        record: &record, fetched_at: query.now,
                    }, cancel).map_err(CachedLookupError::Cache)?;
                    result.omdb = record;
                }
                Err(ProviderError::Cancelled) => return Err(CachedLookupError::Cancelled),
                Err(_) => {
                    result.warnings.push(LookupWarning::OmdbUnavailable);
                    if result.omdb["imdb_rating"].as_str().is_none_or(str::is_empty)
                        && !result.omdb["imdb_rating"].is_number()
                    {
                        result.omdb = json!({"imdb_status":"Çevrimiçi bilgi alınamadı"});
                    }
                }
            }
        }
        None => result.omdb = json!({"imdb_status":"OMDb anahtarı gerekli"}),
        Some(_) => {}
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;

    fn query(force_refresh: bool) -> ArchiveLookup<'static> {
        ArchiveLookup {
            key: "Dizi|dizi|2024",
            title: "Dizi",
            year: "2024",
            series: true,
            omdb_key: Some("demo"),
            now: 1_800_000_000.0,
            force_refresh,
        }
    }

    #[test]
    fn series_matching_accepts_punctuation_and_subtitle_initials_without_confusing_spinoffs() {
        assert_eq!(series_title_match_rank("Law.and.Order.SVU", "Law & Order: Special Victims Unit"), 1);
        assert_eq!(series_title_match_rank("Star Trek TNG", "Star Trek: The Next Generation"), 1);
        assert_eq!(series_title_match_rank("Chicago P.D.", "Chicago PD"), 2);
        assert_eq!(series_title_match_rank("Star Trek DS9", "Star Trek: The Next Generation"), 0);
        assert_eq!(series_title_match_rank("Law and Order SVU", "Law & Order: Organized Crime"), 0);
        assert_eq!(series_title_match_rank("Law and Order", "Law & Order: Special Victims Unit"), 0);
    }

    #[test]
    fn stores_successful_provider_results_and_reuses_them_when_offline() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        let show = json!({"match_status":"Eşleşti","imdb_id":"tt1234567","episodes":[{"season":1,"number":1}]});
        let rating = json!({"imdb_status":"Hazır","imdb_rating":"7.5","imdb_votes":"10"});
        let first = lookup_with(&root.0, query(false), &cancel, |_| Ok(show.clone()), |query| {
            assert_eq!(query.imdb_id, Some("tt1234567"));
            Ok(rating.clone())
        }).unwrap();
        assert_eq!(first.tvmaze, show);
        assert_eq!(first.omdb, rating);
        let fresh = lookup_with(&root.0, query(false), &cancel, |_| panic!("fresh TVmaze"),
            |_| panic!("fresh OMDb")).unwrap();
        assert_eq!(fresh.tvmaze, show);
        assert_eq!(fresh.omdb, rating);
        let offline = lookup_with(&root.0, query(true), &cancel,
            |_| Err(ProviderError::Timeout), |_| Err(ProviderError::Timeout)).unwrap();
        assert_eq!(offline.tvmaze, show);
        assert_eq!(offline.omdb, rating);
        assert_eq!(offline.warnings, [LookupWarning::TvmazeUnavailable, LookupWarning::OmdbUnavailable]);
    }

    #[test]
    #[cfg(windows)]
    #[ignore = "requires live internet access to api.tvmaze.com"]
    fn live_winhttp_tvmaze_lookup_populates_cache_and_episodes() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        let res = native_cached_lookup(
            &root.0,
            ArchiveLookup {
                key: "Dizi|Game of Thrones|2011",
                title: "Game of Thrones",
                year: "2011",
                series: true,
                omdb_key: None,
                now: 1_800_000_000.0,
                force_refresh: true,
            },
            &cancel,
        )
        .expect("live WinHTTP TVmaze lookup");
        assert_eq!(res.tvmaze["match_status"], "Eşleşti");
        assert!(res.tvmaze["episodes"].as_array().unwrap().len() >= 70);
        assert_eq!(res.omdb["imdb_status"], "OMDb anahtarı gerekli");
    }
}
