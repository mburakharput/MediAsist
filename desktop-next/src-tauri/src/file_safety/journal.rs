use super::{
    ExistingPathError, Fingerprint, FingerprintError, PublishError, open_existing_file,
    publish_prepared, windows_handle::open_containing_directories, windows_relative_path,
};
use serde::{Deserialize, Serialize};
use std::{
    fs::OpenOptions,
    io::{self, Read, Write},
    path::Path,
    sync::atomic::{AtomicBool, Ordering},
};

const VERSION: u8 = 1;
const LIMIT: usize = 32 * 1024;
const COMMIT: &[u8] = b"committed\n";

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Intent {
    version: u8,
    source: String,
    target: String,
    expected: Fingerprint,
}

#[derive(Debug)]
pub enum JournalError {
    Path(ExistingPathError),
    Io(io::Error),
    InvalidRecord,
    Publish(PublishError),
    CommitRecord(io::Error),
    Verification(FingerprintError),
    UndoConflict,
}

#[derive(Debug, PartialEq, Eq)]
pub enum RecoveryState {
    Pending,
    Published,
    Committed,
    Conflict,
}

pub(crate) struct JournalDescription {
    pub source: String,
    pub target: String,
    pub committed: bool,
}

/// Reads the durable record without opening or hashing either media file.
pub(crate) fn describe_journal(root: &Path, journal: &str) -> Result<JournalDescription, JournalError> {
    let (intent, committed) = read_journal(root, journal, &AtomicBool::new(false))?;
    Ok(JournalDescription { source: intent.source, target: intent.target, committed })
}

/// Writes the intent before publishing. The journal path must be new and all
/// directories must be controlled by the caller. A CommitRecord error means
/// publication succeeded and the journal must be inspected before retrying.
pub fn publish_with_journal(
    root: &Path,
    journal: &str,
    source: &str,
    target: &str,
    expected: &Fingerprint,
    cancel: &AtomicBool,
) -> Result<(), JournalError> {
    if cancel.load(Ordering::Relaxed) {
        return Err(JournalError::Verification(FingerprintError::Cancelled));
    }
    let intent = Intent {
        version: VERSION,
        source: source.to_owned(),
        target: target.to_owned(),
        expected: *expected,
    };
    validate(&intent)?;
    let journal_name = windows_relative_path(journal).map_err(|_| JournalError::InvalidRecord)?;
    if [&intent.source, &intent.target].iter().any(|name| {
        windows_relative_path(name).is_ok_and(|path| {
            path.to_string_lossy().to_uppercase() == journal_name.to_string_lossy().to_uppercase()
        })
    }) {
        return Err(JournalError::InvalidRecord);
    }
    let mut data = serde_json::to_vec(&intent).map_err(|_| JournalError::InvalidRecord)?;
    data.push(b'\n');
    if data.len() + COMMIT.len() > LIMIT {
        return Err(JournalError::InvalidRecord);
    }
    let (path, _directories) =
        open_containing_directories(root, journal).map_err(JournalError::Path)?;
    let mut log = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(path)
        .map_err(JournalError::Io)?;
    log.write_all(&data)
        .and_then(|()| log.sync_all())
        .map_err(JournalError::Io)?;

    publish_prepared(root, source, target, expected, cancel).map_err(JournalError::Publish)?;
    log.write_all(COMMIT)
        .and_then(|()| log.sync_all())
        .map_err(JournalError::CommitRecord)
}

fn validate(intent: &Intent) -> Result<(), JournalError> {
    if intent.version != VERSION {
        return Err(JournalError::InvalidRecord);
    }
    for path in [&intent.source, &intent.target] {
        windows_relative_path(path).map_err(|_| JournalError::InvalidRecord)?;
    }
    Ok(())
}

/// Determines the observed state in a quiescent, caller-controlled tree
/// without modifying files or replaying a move.
pub fn inspect_journal(
    root: &Path,
    journal: &str,
    cancel: &AtomicBool,
) -> Result<RecoveryState, JournalError> {
    let (intent, committed) = read_journal(root, journal, cancel)?;
    let source = observe(root, &intent.source, &intent.expected, cancel)?;
    let target = observe(root, &intent.target, &intent.expected, cancel)?;
    Ok(match (committed, source, target) {
        (false, Some(true), None) => RecoveryState::Pending,
        (false, None, Some(true)) => RecoveryState::Published,
        (true, None, Some(true)) => RecoveryState::Committed,
        _ => RecoveryState::Conflict,
    })
}

/// Records the verified replacement produced by an app-owned metadata edit.
pub(crate) fn update_after_metadata(
    root: &Path,
    journal: &str,
    backup: &str,
    replacement: &Fingerprint,
    cancel: &AtomicBool,
) -> Result<(), JournalError> {
    let (mut intent, committed) = read_journal(root, journal, cancel)?;
    if !committed
        || observe(root, &intent.source, &intent.expected, cancel)?.is_some()
        || (!backup.is_empty() && observe(root, backup, &intent.expected, cancel)? != Some(true))
    {
        return Err(JournalError::UndoConflict);
    }
    if observe(root, &intent.target, replacement, cancel)? != Some(true) {
        return Err(JournalError::UndoConflict);
    }
    intent.expected = *replacement;
    let mut data = serde_json::to_vec(&intent).map_err(|_| JournalError::InvalidRecord)?;
    data.push(b'\n');
    data.extend_from_slice(COMMIT);
    if data.len() > LIMIT {
        return Err(JournalError::InvalidRecord);
    }
    super::replace_owned_bytes(root, journal, &data, cancel).map_err(JournalError::Publish)
}

/// Reverses a completed single-file move using a new journal. The reverse
/// publish rechecks the content and refuses to replace the original name.
pub fn undo_committed(
    root: &Path,
    journal: &str,
    undo_journal: &str,
    cancel: &AtomicBool,
) -> Result<(), JournalError> {
    undo_record(root, journal, undo_journal, cancel, true)
}

/// Used when publication succeeded but writing its commit marker failed.
pub(crate) fn undo_published(
    root: &Path,
    journal: &str,
    undo_journal: &str,
    cancel: &AtomicBool,
) -> Result<(), JournalError> {
    undo_record(root, journal, undo_journal, cancel, false)
}

fn undo_record(
    root: &Path,
    journal: &str,
    undo_journal: &str,
    cancel: &AtomicBool,
    require_commit: bool,
) -> Result<(), JournalError> {
    let (intent, committed) = read_journal(root, journal, cancel)?;
    if (require_commit && !committed)
        || observe(root, &intent.source, &intent.expected, cancel)?.is_some()
        || observe(root, &intent.target, &intent.expected, cancel)? != Some(true)
    {
        return Err(JournalError::UndoConflict);
    }
    super::ensure_destination_parent(root, &intent.source).map_err(JournalError::Path)?;
    publish_with_journal(
        root,
        undo_journal,
        &intent.target,
        &intent.source,
        &intent.expected,
        cancel,
    )
}

fn read_journal(
    root: &Path,
    journal: &str,
    cancel: &AtomicBool,
) -> Result<(Intent, bool), JournalError> {
    if cancel.load(Ordering::Relaxed) {
        return Err(JournalError::Verification(FingerprintError::Cancelled));
    }
    let mut opened = open_existing_file(root, journal).map_err(JournalError::Path)?;
    let mut bytes = Vec::new();
    opened
        .reader()
        .take((LIMIT + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(JournalError::Io)?;
    if bytes.len() > LIMIT {
        return Err(JournalError::InvalidRecord);
    }
    let newline = bytes
        .iter()
        .position(|&b| b == b'\n')
        .ok_or(JournalError::InvalidRecord)?;
    let intent: Intent =
        serde_json::from_slice(&bytes[..newline]).map_err(|_| JournalError::InvalidRecord)?;
    validate(&intent)?;
    let marker = &bytes[newline + 1..];
    if !COMMIT.starts_with(marker) {
        return Err(JournalError::InvalidRecord);
    }
    Ok((intent, marker == COMMIT))
}

fn observe(
    root: &Path,
    path: &str,
    expected: &Fingerprint,
    cancel: &AtomicBool,
) -> Result<Option<bool>, JournalError> {
    let mut file = match open_existing_file(root, path) {
        Ok(file) => file,
        Err(ExistingPathError::Io { path: failed, source })
            if source.kind() == io::ErrorKind::NotFound
                && windows_relative_path(path).is_ok_and(|relative| {
                    let full = root.join(relative);
                    full == failed || (full.starts_with(&failed) && failed.starts_with(root))
                }) =>
        {
            return Ok(None);
        }
        Err(error) => return Err(JournalError::Path(error)),
    };
    match file.verify_fingerprint(expected, cancel) {
        Ok(()) => Ok(Some(true)),
        Err(FingerprintError::Conflict) => Ok(Some(false)),
        Err(error) => Err(JournalError::Verification(error)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;
    use std::fs;

    #[test]
    fn undo_recreates_missing_source_folders_and_preserves_conflicts() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        let source = "Downloads/Season/Episode.mkv";
        fs::create_dir_all(root.0.join("Downloads/Season")).unwrap();
        fs::write(root.0.join(source), b"episode").unwrap();
        let expected = open_existing_file(&root.0, source).unwrap().fingerprint(&cancel).unwrap();
        publish_with_journal(&root.0, "move.jsonl", source, "Episode.mkv", &expected, &cancel).unwrap();
        fs::remove_dir(root.0.join("Downloads/Season")).unwrap();
        fs::remove_dir(root.0.join("Downloads")).unwrap();

        fs::write(root.0.join("Downloads"), b"unrelated").unwrap();
        assert!(undo_committed(&root.0, "move.jsonl", "undo.jsonl", &cancel).is_err());
        assert_eq!(fs::read(root.0.join("Downloads")).unwrap(), b"unrelated");
        assert_eq!(fs::read(root.0.join("Episode.mkv")).unwrap(), b"episode");
        fs::remove_file(root.0.join("Downloads")).unwrap();

        undo_committed(&root.0, "move.jsonl", "undo.jsonl", &cancel).unwrap();
        assert_eq!(fs::read(root.0.join(source)).unwrap(), b"episode");
        assert!(!root.0.join("Episode.mkv").exists());
    }

    #[test]
    fn undo_preserves_verified_mkv_edit_and_refuses_a_later_change() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        fs::write(root.0.join("old.mkv"), b"original title").unwrap();
        let expected = open_existing_file(&root.0, "old.mkv").unwrap().fingerprint(&cancel).unwrap();
        publish_with_journal(&root.0, "move.jsonl", "old.mkv", "new.mkv", &expected, &cancel).unwrap();
        fs::rename(root.0.join("new.mkv"), root.0.join("original.backup")).unwrap();
        fs::write(root.0.join("new.mkv"), b"new title").unwrap();
        let edited = open_existing_file(&root.0, "new.mkv").unwrap().fingerprint(&cancel).unwrap();
        update_after_metadata(&root.0, "move.jsonl", "original.backup", &edited, &cancel).unwrap();
        fs::write(root.0.join("new.mkv"), b"unrelated edit").unwrap();
        assert!(matches!(undo_committed(&root.0, "move.jsonl", "undo.jsonl", &cancel), Err(JournalError::UndoConflict)));
        assert!(!root.0.join("old.mkv").exists());
        fs::write(root.0.join("new.mkv"), b"new title").unwrap();
        undo_committed(&root.0, "move.jsonl", "undo.jsonl", &cancel).unwrap();
        assert_eq!(fs::read(root.0.join("old.mkv")).unwrap(), b"new title");
    }

    #[test]
    fn journal_distinguishes_pending_published_and_committed() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        fs::write(root.0.join("stage"), b"ready").unwrap();
        let expected = open_existing_file(&root.0, "stage")
            .unwrap()
            .fingerprint(&cancel)
            .unwrap();
        let intent = Intent {
            version: VERSION,
            source: "stage".into(),
            target: "target".into(),
            expected,
        };
        let mut record = serde_json::to_vec(&intent).unwrap();
        record.push(b'\n');
        let log = root.0.join("intent");
        fs::write(&log, &record).unwrap();
        assert_eq!(
            inspect_journal(&root.0, "intent", &cancel).unwrap(),
            RecoveryState::Pending
        );
        publish_prepared(&root.0, "stage", "target", &expected, &cancel).unwrap();
        assert_eq!(
            inspect_journal(&root.0, "intent", &cancel).unwrap(),
            RecoveryState::Published
        );
        record.extend_from_slice(b"comm");
        fs::write(&log, &record).unwrap();
        assert_eq!(
            inspect_journal(&root.0, "intent", &cancel).unwrap(),
            RecoveryState::Published
        );
        record.extend_from_slice(b"itted\n");
        fs::write(&log, &record).unwrap();
        assert_eq!(
            inspect_journal(&root.0, "intent", &cancel).unwrap(),
            RecoveryState::Committed
        );
        fs::write(root.0.join("target"), b"other").unwrap();
        assert_eq!(
            inspect_journal(&root.0, "intent", &cancel).unwrap(),
            RecoveryState::Conflict
        );
        fs::write(&log, b"{\"version\":1").unwrap();
        assert!(matches!(
            inspect_journal(&root.0, "intent", &cancel),
            Err(JournalError::InvalidRecord)
        ));
    }

    #[test]
    fn publication_records_commit_without_replacing_an_existing_journal() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        fs::write(root.0.join("stage"), b"ready").unwrap();
        let expected = open_existing_file(&root.0, "stage")
            .unwrap()
            .fingerprint(&cancel)
            .unwrap();
        fs::write(root.0.join("log"), b"existing log").unwrap();
        assert!(matches!(
            publish_with_journal(&root.0, "log", "stage", "target", &expected, &cancel),
            Err(JournalError::Io(error)) if error.kind() == io::ErrorKind::AlreadyExists
        ));
        assert_eq!(fs::read(root.0.join("log")).unwrap(), b"existing log");
        assert!(root.0.join("stage").exists());
        publish_with_journal(&root.0, "new-log", "stage", "target", &expected, &cancel).unwrap();
        assert_eq!(
            inspect_journal(&root.0, "new-log", &cancel).unwrap(),
            RecoveryState::Committed
        );
    }

    #[test]
    fn undo_requires_original_target_contents_and_an_empty_source_name() {
        let root = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        fs::write(root.0.join("stage"), b"ready").unwrap();
        let expected = open_existing_file(&root.0, "stage")
            .unwrap()
            .fingerprint(&cancel)
            .unwrap();
        publish_with_journal(&root.0, "log", "stage", "target", &expected, &cancel).unwrap();
        fs::write(root.0.join("stage"), b"collision").unwrap();
        assert!(matches!(
            undo_committed(&root.0, "log", "undo-log", &cancel),
            Err(JournalError::UndoConflict)
        ));
        assert_eq!(fs::read(root.0.join("stage")).unwrap(), b"collision");
        fs::remove_file(root.0.join("stage")).unwrap();
        fs::write(root.0.join("target"), b"other").unwrap();
        assert!(matches!(
            undo_committed(&root.0, "log", "undo-log", &cancel),
            Err(JournalError::UndoConflict)
        ));
        assert!(!root.0.join("undo-log").exists());
        fs::write(root.0.join("target"), b"ready").unwrap();
        undo_committed(&root.0, "log", "undo-log", &cancel).unwrap();
        assert_eq!(fs::read(root.0.join("stage")).unwrap(), b"ready");
        assert!(!root.0.join("target").exists());
        assert!(root.0.join("log").exists());
        assert_eq!(
            inspect_journal(&root.0, "undo-log", &cancel).unwrap(),
            RecoveryState::Committed
        );
    }
}
