use super::{TVMAZE_LOOKUP_VERSION, read_provider_cache, timestamp};
use crate::file_safety::{
    ExistingPathError, PublishError, lock_owned_file, open_existing_file, replace_owned_bytes,
};
use serde_json::{Map, Value, json};
use std::{
    io::{self, Read},
    path::Path,
    sync::atomic::{AtomicBool, Ordering},
};

const CACHE_NAME: &str = "arsiv_analiz.json";
const LOCK_NAME: &str = "arsiv_analiz.lock";
const MAX_BYTES: usize = 64 * 1024 * 1024;

#[derive(Debug)]
pub enum CacheError {
    Busy,
    Cancelled,
    Superseded,
    Invalid,
    File(ExistingPathError),
    Read(io::Error),
    Write(PublishError),
}

pub enum CacheUpdate<'a> {
    Tvmaze { record: &'a Value, fetched_at: f64, selected_show_id: Option<u32> },
    Omdb { record: &'a Value, fetched_at: f64 },
    SelectShow { show_id: u32 },
    SelectCandidate { show_id: u32 },
}

/// Reads the app-owned legacy cache. A missing file is an empty cache.
pub fn load_cache(root: &Path) -> Result<Map<String, Value>, CacheError> {
    let mut file = match open_existing_file(root, CACHE_NAME) {
        Ok(file) => file,
        Err(ExistingPathError::Io { path, source })
            if source.kind() == io::ErrorKind::NotFound && path == root.join(CACHE_NAME) =>
        {
            return Ok(Map::new());
        }
        Err(error) => return Err(CacheError::File(error)),
    };
    let mut bytes = Vec::new();
    file.reader().take((MAX_BYTES + 1) as u64).read_to_end(&mut bytes)
        .map_err(CacheError::Read)?;
    if bytes.len() > MAX_BYTES {
        return Err(CacheError::Invalid);
    }
    let header: Value = serde_json::from_slice(&bytes).map_err(|_| CacheError::Invalid)?;
    if header["version"] != 1 || !header["records"].is_object() {
        return Err(CacheError::Invalid);
    }
    Ok(read_provider_cache(&bytes))
}

/// Merges one provider result into the version-1 cache under a writer lock.
/// The caller supplies an absolute, application-controlled settings directory.
pub fn update_cache(
    root: &Path,
    key: &str,
    update: CacheUpdate<'_>,
    cancel: &AtomicBool,
) -> Result<(), CacheError> {
    if cancel.load(Ordering::Relaxed) {
        return Err(CacheError::Cancelled);
    }
    if key.is_empty() || key.len() > 4096 {
        return Err(CacheError::Invalid);
    }
    let _lock = lock_owned_file(root, LOCK_NAME).map_err(|error| {
        // ERROR_SHARING_VIOLATION is the expected result of a concurrent write.
        if matches!(&error, ExistingPathError::Io { source, .. } if source.raw_os_error() == Some(32)) {
            CacheError::Busy
        } else {
            CacheError::File(error)
        }
    })?;
    let mut records = load_cache(root)?;
    let entry = records.entry(key.to_owned()).or_insert_with(|| json!({}));
    let entry = entry.as_object_mut().expect("cache records are validated objects");
    match update {
        CacheUpdate::Tvmaze { record, fetched_at, selected_show_id } => {
            if !record.is_object()
                || record.get("episodes").is_some_and(|episodes| !episodes.is_array())
                || !fetched_at.is_finite()
            {
                return Err(CacheError::Invalid);
            }
            let previous_id = entry.get("selected_show_id").and_then(Value::as_u64)
                .and_then(|id| u32::try_from(id).ok());
            if previous_id != selected_show_id
                || entry.get("tvmaze_at").and_then(timestamp).is_some_and(|stamp| stamp > fetched_at)
            {
                return Err(CacheError::Superseded);
            }
            entry.insert("tvmaze".into(), record.clone());
            entry.insert("tvmaze_at".into(), json!(fetched_at));
            entry.insert("lookup_version".into(), json!(TVMAZE_LOOKUP_VERSION));
        }
        CacheUpdate::Omdb { record, fetched_at } => {
            if !record.is_object() || !fetched_at.is_finite() {
                return Err(CacheError::Invalid);
            }
            if entry.get("imdb_at").and_then(timestamp).is_some_and(|stamp| stamp > fetched_at) {
                return Err(CacheError::Superseded);
            }
            let fields: Map<_, _> = ["imdb_status", "imdb_rating", "imdb_votes"].into_iter()
                .filter_map(|field| record.get(field).map(|value| (field.to_owned(), value.clone())))
                .collect();
            entry.insert("imdb".into(), Value::Object(fields));
            entry.insert("imdb_at".into(), json!(fetched_at));
        }
        CacheUpdate::SelectShow { show_id } if show_id > 0 => {
            entry.insert("selected_show_id".into(), json!(show_id));
            entry.insert("tvmaze_at".into(), json!(0));
        }
        CacheUpdate::SelectCandidate { show_id } if show_id > 0 => {
            let listed = entry
                .get("tvmaze")
                .and_then(|record| record.get("candidates"))
                .and_then(Value::as_array)
                .is_some_and(|candidates| candidates.iter()
                    .any(|candidate| candidate["id"].as_u64() == Some(u64::from(show_id))));
            if !listed {
                return Err(CacheError::Superseded);
            }
            entry.remove("imdb");
            entry.remove("imdb_at");
            entry.insert("selected_show_id".into(), json!(show_id));
            entry.insert("tvmaze_at".into(), json!(0));
        }
        CacheUpdate::SelectShow { .. } => return Err(CacheError::Invalid),
        CacheUpdate::SelectCandidate { .. } => return Err(CacheError::Invalid),
    }
    let bytes = serde_json::to_vec(&json!({"version": 1, "records": records}))
        .map_err(|_| CacheError::Invalid)?;
    if bytes.len() > MAX_BYTES {
        return Err(CacheError::Invalid);
    }
    replace_owned_bytes(root, CACHE_NAME, &bytes, cancel).map_err(CacheError::Write)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;
    use std::fs;

    #[test]
    fn cache_merges_provider_data_and_retains_existing_records() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        fs::write(root.0.join(CACHE_NAME), br#"{"version":1,"records":{"old":{"selected_show_id":7},"series":{"imdb":{"imdb_rating":"7.2"}}}}"#).unwrap();
        update_cache(&root.0, "series", CacheUpdate::Tvmaze {
            record: &json!({"match_status":"Eşleşti","episodes":[]}),
            fetched_at: 12.0,
            selected_show_id: None,
        }, &cancel).unwrap();
        update_cache(&root.0, "series", CacheUpdate::SelectShow { show_id: 9 }, &cancel).unwrap();
        let records = load_cache(&root.0).unwrap();
        assert_eq!(records["old"]["selected_show_id"], 7);
        assert_eq!(records["series"]["selected_show_id"], 9);
        assert_eq!(records["series"]["tvmaze_at"], 0);
        assert_eq!(records["series"]["imdb"]["imdb_rating"], "7.2");
        assert_eq!(records["series"]["tvmaze"]["match_status"], "Eşleşti");
        assert_eq!(fs::read_dir(&root.0).unwrap().count(), 2);
        assert!(matches!(
            update_cache(&root.0, "series", CacheUpdate::Tvmaze {
                record: &json!({"episodes": []}), fetched_at: 13.0, selected_show_id: None,
            }, &cancel),
            Err(CacheError::Superseded)
        ));
    }

    #[test]
    fn cache_refuses_concurrent_writers_and_preserves_invalid_files() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        let lock = lock_owned_file(&root.0, LOCK_NAME).unwrap();
        assert!(matches!(
            update_cache(&root.0, "series", CacheUpdate::SelectShow { show_id: 9 }, &cancel),
            Err(CacheError::Busy)
        ));
        drop(lock);
        assert!(!root.0.join(CACHE_NAME).exists());
        fs::write(root.0.join(CACHE_NAME), b"broken cache").unwrap();
        assert!(matches!(
            update_cache(&root.0, "series", CacheUpdate::SelectShow { show_id: 9 }, &cancel),
            Err(CacheError::Invalid)
        ));
        assert_eq!(fs::read(root.0.join(CACHE_NAME)).unwrap(), b"broken cache");
    }
}
