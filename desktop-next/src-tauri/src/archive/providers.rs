use regex::Regex;
use serde_json::{Map, Value, json};
use std::sync::LazyLock;

mod cache_store;
pub use cache_store::{CacheError, CacheUpdate, load_cache, update_cache};
mod refresh;
pub use refresh::{
    ArchiveLookup, CachedLookup, CachedLookupError, LookupWarning,
};
#[cfg(windows)]
pub use refresh::native_cached_lookup;

static RATING: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r"\A\d+(?:\.\d+)?\z").unwrap());
pub(crate) const TVMAZE_LOOKUP_VERSION: u64 = 3;
const CACHE_TTL: f64 = 14.0 * 24.0 * 60.0 * 60.0;

#[derive(Debug, PartialEq)]
pub enum ShowSelection<'a> {
    Matched(&'a Value),
    NeedsSelection(Vec<&'a Value>),
    NoMatch,
}

fn field_text<'a>(value: &'a Value, field: &str) -> &'a str {
    value[field].as_str().unwrap_or("")
}

/// Applies the year/ambiguity rule to already exact, distinct candidates.
pub fn select_tvmaze_show<'a>(exact: &'a [Value], year: &str) -> ShowSelection<'a> {
    let dated: Vec<_> = if year.is_empty() {
        exact.iter().collect()
    } else {
        exact.iter().filter(|show| {
            field_text(show, "premiered").chars().take(4).eq(year.chars())
        }).collect()
    };
    match dated.as_slice() {
        [show] => ShowSelection::Matched(show),
        [] if exact.is_empty() => ShowSelection::NoMatch,
        [] => ShowSelection::NeedsSelection(exact.iter().collect()),
        _ => ShowSelection::NeedsSelection(dated),
    }
}

fn integer(value: &Value) -> Option<i64> {
    value.as_i64().or_else(|| value.as_str()?.trim().parse().ok())
}

pub(crate) fn official_episode_url(value: &str) -> Option<&str> {
    let path = value.strip_prefix("https://www.tvmaze.com/episodes/")?;
    let mut parts = path.split('/');
    let episode_id = parts.next()?;
    if !episode_id.parse::<u64>().is_ok_and(|id| id > 0) { return None; }
    let slug = parts.next();
    if parts.next().is_some() || slug.is_some_and(|slug| slug.is_empty()
        || !slug.bytes().all(|byte| byte.is_ascii_alphanumeric() || b"-_".contains(&byte))) {
        return None;
    }
    Some(value)
}

/// Converts a selected show and its raw episode list to the existing record
/// shape. Specials are preserved; entries with null numbering are omitted.
pub fn tvmaze_record(show: &Value, title: &str, episodes: &[Value]) -> Result<Value, &'static str> {
    let mut selected = Vec::new();
    for entry in episodes {
        if entry["season"].is_null() || entry["number"].is_null() {
            continue;
        }
        let season = integer(&entry["season"]).ok_or("invalid TVmaze season")?;
        let number = integer(&entry["number"]).ok_or("invalid TVmaze episode")?;
        let mut episode = json!({
            "season": season,
            "number": number,
            "airdate": field_text(entry, "airdate"),
        });
        let name = field_text(entry, "name");
        if !name.is_empty() { episode["name"] = json!(name); }
        if let Some(url) = official_episode_url(field_text(entry, "url")) {
            episode["url"] = json!(url);
        }
        selected.push(episode);
    }
    let network = &show["network"]["country"];
    let country = if network.as_object().is_some_and(|value| !value.is_empty()) {
        network
    } else {
        &show["webChannel"]["country"]
    };
    let name = field_text(show, "name");
    Ok(json!({
        "match_status": "Eşleşti",
        "show_id": show["id"],
        "imdb_id": show["externals"]["imdb"],
        "matched_title": if name.is_empty() { title } else { name },
        "premiered": field_text(show, "premiered"),
        "country": field_text(country, "name"),
        "genres": show["genres"].as_array().cloned().unwrap_or_default(),
        "tvmaze_rating": show["rating"]["average"],
        "episodes": selected,
    }))
}

/// Maps the response body from OMDb to the archive rating/status fields.
pub fn omdb_record(body: &Value) -> Value {
    if body["Response"] != "True" {
        let message = field_text(body, "Error");
        return json!({
            "imdb_status": if message.is_empty() { "IMDb kaydı bulunamadı" } else { message }
        });
    }
    let rating = &body["imdbRating"];
    let valid = match rating {
        Value::String(text) => RATING.is_match(text),
        Value::Number(number) => number.as_f64().is_some_and(|value| value != 0.0)
            && RATING.is_match(&number.to_string()),
        _ => false,
    };
    json!({
        "imdb_status": if valid { "Hazır" } else { "Puan yok" },
        "imdb_rating": if valid { rating.clone() } else { json!("") },
        "imdb_votes": if body["imdbVotes"] == "N/A" { json!("") } else { body["imdbVotes"].clone() },
    })
}

fn timestamp(value: &Value) -> Option<f64> {
    match value {
        Value::Null | Value::Bool(false) => Some(0.0),
        Value::Bool(true) => Some(1.0),
        Value::Number(number) => number.as_f64(),
        Value::String(text) if text.is_empty() => Some(0.0),
        Value::String(text) => text.trim().parse::<f64>().ok(),
        _ => None,
    }.filter(|stamp| stamp.is_finite())
}

/// Reads the versioned legacy cache and ignores malformed entries individually.
pub fn read_provider_cache(data: &[u8]) -> Map<String, Value> {
    let Ok(cache) = serde_json::from_slice::<Value>(data) else {
        return Map::new();
    };
    if cache["version"] != 1 {
        return Map::new();
    }
    let Some(records) = cache["records"].as_object() else {
        return Map::new();
    };
    records.iter().filter(|(_, entry)| {
        entry.as_object().is_some_and(|entry| {
            ["tvmaze", "imdb"].into_iter().all(|key| entry.get(key).is_none_or(Value::is_object))
                && ["tvmaze_at", "imdb_at"].into_iter().all(|key| {
                    entry.get(key).is_none_or(|stamp| timestamp(stamp).is_some())
                })
                && entry.get("tvmaze").and_then(|value| value.get("episodes"))
                    .is_none_or(Value::is_array)
        })
    }).map(|(key, entry)| (key.clone(), entry.clone())).collect()
}

pub fn refresh_tvmaze(entry: &Value, now: f64, force: bool) -> bool {
    let stamp = timestamp(&entry["tvmaze_at"]).unwrap_or(0.0);
    force || now - stamp > CACHE_TTL
        || (entry["lookup_version"].as_u64().unwrap_or(0) < TVMAZE_LOOKUP_VERSION
            && entry["tvmaze"]["match_status"] != "Eşleşti")
}

pub fn refresh_omdb(entry: &Value, now: f64, force: bool) -> bool {
    force || now - timestamp(&entry["imdb_at"]).unwrap_or(0.0) > CACHE_TTL
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn recorded_provider_cases_match_legacy_contracts() {
        let cases: Value = serde_json::from_str(include_str!(
            "../../../contracts/v1/archive_providers.fixture.json"
        ))
        .unwrap();
        for case in cases["selection"].as_array().unwrap() {
            let result = select_tvmaze_show(
                case["shows"].as_array().unwrap(),
                case["year"].as_str().unwrap(),
            );
            let actual = match result {
                ShowSelection::Matched(show) => json!({"matched":show["id"]}),
                ShowSelection::NeedsSelection(shows) => {
                    json!({"candidates":shows.iter().map(|show| &show["id"]).collect::<Vec<_>>()})
                }
                ShowSelection::NoMatch => json!({"candidates":[]}),
            };
            assert_eq!(actual, case["expected"]);
        }
        for case in cases["tvmaze"].as_array().unwrap() {
            assert_eq!(
                tvmaze_record(
                    &case["show"],
                    case["title"].as_str().unwrap(),
                    case["episodes"].as_array().unwrap(),
                )
                .unwrap(),
                case["expected"]
            );
        }
        for case in cases["omdb"].as_array().unwrap() {
            assert_eq!(omdb_record(&case["body"]), case["expected"]);
        }
    }

    #[test]
    fn fresh_ambiguous_cache_uses_current_lookup_version_but_legacy_is_refreshed() {
        let now = 1_800_000_000.0;
        let mut entry = json!({
            "lookup_version": TVMAZE_LOOKUP_VERSION,
            "tvmaze_at": now,
            "tvmaze": {"match_status":"Eşleşme gerekli", "episodes":[],
                "candidates":[{"id":9,"name":"Dizi"}]}
        });
        assert!(!refresh_tvmaze(&entry, now, false));
        assert!(refresh_tvmaze(&entry, now, true));
        assert!(refresh_tvmaze(&entry, now + CACHE_TTL + 1.0, false));
        entry["lookup_version"] = json!(TVMAZE_LOOKUP_VERSION - 1);
        assert!(refresh_tvmaze(&entry, now, false));
        entry["tvmaze"]["match_status"] = json!("Eşleşti");
        assert!(!refresh_tvmaze(&entry, now, false));
    }

    #[test]
    fn cache_retains_valid_records_and_refreshes_stale_or_legacy_misses() {
        let bytes = serde_json::to_vec(&json!({
            "version":1,
            "records":{
                "valid":{"tvmaze":{"episodes":[],"match_status":"Eşleşti"},"tvmaze_at":"100","imdb_at":100},
                "old":{"tvmaze":{"match_status":"TVmaze eşleşmesi yok"},"tvmaze_at":100},
                "bad_episodes":{"tvmaze":{"episodes":null}},
                "bad_stamp":{"tvmaze_at":"infinity"},
                "bad_imdb":{"imdb":[]}
            }
        })).unwrap();
        let entries = read_provider_cache(&bytes);
        assert_eq!(entries.len(), 2);
        let deadline = 100.0 + CACHE_TTL;
        assert!(!refresh_tvmaze(&entries["valid"], deadline, false));
        assert!(refresh_tvmaze(&entries["valid"], deadline + 1.0, false));
        assert!(refresh_tvmaze(&entries["old"], 100.0, false));
        assert!(!refresh_omdb(&entries["valid"], deadline, false));
        assert!(refresh_omdb(&entries["valid"], deadline, true));
        assert!(read_provider_cache(b"{\"version\":2}").is_empty());
    }
}

#[cfg(test)]
mod episode_link_tests {
    use super::official_episode_url;

    #[test]
    fn only_official_https_episode_routes_are_accepted() {
        let valid = "https://www.tvmaze.com/episodes/123/dizi-1x02";
        assert_eq!(official_episode_url(valid), Some(valid));
        assert!(official_episode_url("https://www.tvmaze.com.evil.example/episodes/123").is_none());
        assert!(official_episode_url("https://www.tvmaze.com/episodes/123/../../other").is_none());
        assert!(official_episode_url("http://www.tvmaze.com/episodes/123").is_none());
    }
}
