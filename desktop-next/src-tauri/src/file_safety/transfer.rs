use super::{
    ExistingPathError, Fingerprint, FingerprintError, PublishError, copy_verified,
    open_existing_file, windows_relative_path,
    windows_handle::{open_containing_directories, open_owned_update, remove_verified},
};
use serde::{Deserialize, Serialize};
use std::{
    fs::OpenOptions,
    io::{self, Read, Seek, SeekFrom, Write},
    path::Path,
    sync::atomic::{AtomicBool, Ordering},
};

const LIMIT: usize = 32 * 1024;

#[derive(Clone, Copy)]
pub struct Transfer<'a> {
    pub source_root: &'a Path,
    pub source: &'a str,
    pub target_root: &'a Path,
    pub target: &'a str,
    pub journal: &'a str,
}

#[derive(Debug)]
pub enum TransferError {
    Invalid,
    Path(ExistingPathError),
    Journal(io::Error),
    Copy(PublishError),
    Verification(FingerprintError),
    Remove(PublishError),
    Commit(io::Error),
    UndoConflict,
    RecoveryConflict,
}

#[derive(Debug, PartialEq, Eq)]
pub enum TransferState {
    SourceRetained,
    CopyVerified,
    SourceRemoved,
    Committed,
    Conflict,
}

#[derive(Serialize, Deserialize)]
#[serde(tag = "phase", rename_all = "snake_case", deny_unknown_fields)]
enum Record {
    Intent { version: u8, source_root: String, target_root: String, source: String, target: String, expected: Fingerprint },
    Verified { target: Fingerprint },
    Committed,
}

fn cancelled(cancel: &AtomicBool) -> Result<(), TransferError> {
    if cancel.load(Ordering::Relaxed) {
        Err(TransferError::Verification(FingerprintError::Cancelled))
    } else {
        Ok(())
    }
}

fn append(log: &mut std::fs::File, record: &Record) -> io::Result<()> {
    let bytes = serde_json::to_vec(record).map_err(io::Error::other)?;
    log.write_all(&bytes)?;
    log.write_all(b"\n")?;
    log.sync_all()
}

fn destination_matches(
    transfer: Transfer<'_>,
    expected: &Fingerprint,
    cancel: &AtomicBool,
) -> Result<(super::OpenedFile, Fingerprint), TransferError> {
    let mut target = open_existing_file(transfer.target_root, transfer.target)
        .map_err(TransferError::Path)?;
    let receipt = target.fingerprint(cancel).map_err(TransferError::Verification)?;
    if receipt.size != expected.size || receipt.sha256 != expected.sha256 {
        return Err(TransferError::Verification(FingerprintError::Conflict));
    }
    Ok((target, receipt))
}

/// Copies and verifies a file across two explicitly trusted local roots.
/// Neither root nor the journal path may be supplied by archive contents.
/// The source is removed only after the verified destination receipt is synced.
pub fn move_verified(
    transfer: Transfer<'_>,
    expected: &Fingerprint,
    cancel: &AtomicBool,
) -> Result<(), TransferError> {
    cancelled(cancel)?;
    let source_root = transfer.source_root.to_str().ok_or(TransferError::Invalid)?;
    let target_root = transfer.target_root.to_str().ok_or(TransferError::Invalid)?;
    if source_root.len() > 2048 || target_root.len() > 2048 {
        return Err(TransferError::Invalid);
    }
    for path in [transfer.source, transfer.target, transfer.journal] {
        windows_relative_path(path).map_err(|_| TransferError::Invalid)?;
        if path.len() > 2048 {
            return Err(TransferError::Invalid);
        }
    }
    let normalized = |relative: &str| {
        windows_relative_path(relative)
            .expect("validated path")
            .to_string_lossy()
            .to_uppercase()
    };
    let journal_name = normalized(transfer.journal);
    if normalized(transfer.source) == journal_name
        || (transfer.source_root == transfer.target_root
            && normalized(transfer.target) == journal_name)
    {
        return Err(TransferError::Invalid);
    }
    let (journal, _parents) = open_containing_directories(transfer.source_root, transfer.journal)
        .map_err(TransferError::Path)?;
    let mut log = OpenOptions::new().write(true).create_new(true).open(journal)
        .map_err(TransferError::Journal)?;
    append(&mut log, &Record::Intent {
        version: 1,
        source_root: source_root.into(),
        target_root: target_root.into(),
        source: transfer.source.into(),
        target: transfer.target.into(),
        expected: *expected,
    }).map_err(TransferError::Journal)?;
    copy_verified(transfer.source_root, transfer.source, transfer.target_root, transfer.target,
        expected, cancel).map_err(TransferError::Copy)?;
    let (_target, receipt) = destination_matches(transfer, expected, cancel)?;
    append(&mut log, &Record::Verified { target: receipt }).map_err(TransferError::Journal)?;
    remove_verified(transfer.source_root, transfer.source, expected, cancel)
        .map_err(TransferError::Remove)?;
    append(&mut log, &Record::Committed).map_err(TransferError::Commit)
}

/// Inspects durable phases and current file fingerprints without replaying.
pub fn inspect_transfer(
    transfer: Transfer<'_>,
    cancel: &AtomicBool,
) -> Result<TransferState, TransferError> {
    let (expected, receipt, committed) = read_transfer(transfer, cancel)?;
    let source = observe(transfer.source_root, transfer.source, cancel)?;
    let target = observe(transfer.target_root, transfer.target, cancel)?;
    Ok(match (source, target, receipt, committed) {
        (Some(actual), None, None, false) if actual == expected => TransferState::SourceRetained,
        (Some(actual), Some(copy), Some(receipt), false)
            if actual == expected && copy == receipt => TransferState::CopyVerified,
        (None, Some(copy), Some(receipt), false) if copy == receipt => TransferState::SourceRemoved,
        (None, Some(copy), Some(receipt), true) if copy == receipt => TransferState::Committed,
        _ => TransferState::Conflict,
    })
}

/// Reverses a committed two-root transfer. The new journal lives under the
/// original target root, which is now the source root for the reverse move.
pub fn undo_transfer(
    transfer: Transfer<'_>,
    undo_journal: &str,
    cancel: &AtomicBool,
) -> Result<(), TransferError> {
    let (_, receipt, committed) = read_transfer(transfer, cancel)?;
    let receipt = receipt.filter(|_| committed).ok_or(TransferError::UndoConflict)?;
    if observe(transfer.source_root, transfer.source, cancel)?.is_some()
        || observe(transfer.target_root, transfer.target, cancel)? != Some(receipt)
    {
        return Err(TransferError::UndoConflict);
    }
    move_verified(
        Transfer {
            source_root: transfer.target_root,
            source: transfer.target,
            target_root: transfer.source_root,
            target: transfer.source,
            journal: undo_journal,
        },
        &receipt,
        cancel,
    )
}

/// Explicitly resumes a transfer only if its durable verified receipt still
/// matches the destination and the original source has not changed.
pub fn resume_transfer(transfer: Transfer<'_>, cancel: &AtomicBool) -> Result<(), TransferError> {
    cancelled(cancel)?;
    let (mut log, _parents) = open_owned_update(transfer.source_root, transfer.journal, false)
        .map_err(TransferError::Path)?;
    let bytes = read_log(&mut log)?;
    let record = parse_record(transfer.source_root, transfer.target_root, &bytes)?;
    if record.source != transfer.source || record.target != transfer.target {
        return Err(TransferError::Invalid);
    }
    let receipt = record.receipt.ok_or(TransferError::RecoveryConflict)?;
    let mut target = open_existing_file(transfer.target_root, transfer.target)
        .map_err(TransferError::Path)?;
    target.verify_fingerprint(&receipt, cancel).map_err(TransferError::Verification)?;
    let source = observe(transfer.source_root, transfer.source, cancel)?;
    if source.is_some_and(|source| source != record.expected)
        || (record.committed && source.is_some())
    {
        return Err(TransferError::RecoveryConflict);
    }
    if record.committed {
        return Ok(());
    }
    cancelled(cancel)?;
    if source.is_some() {
        remove_verified(transfer.source_root, transfer.source, &record.expected, cancel)
            .map_err(TransferError::Remove)?;
    }
    let complete = bytes.iter().rposition(|&byte| byte == b'\n')
        .expect("verified record includes a newline") as u64 + 1;
    log.set_len(complete).and_then(|()| log.seek(SeekFrom::Start(complete)).map(|_| ()))
        .map_err(TransferError::Commit)?;
    append(&mut log, &Record::Committed).map_err(TransferError::Commit)
}

fn read_transfer(
    transfer: Transfer<'_>,
    cancel: &AtomicBool,
) -> Result<(Fingerprint, Option<Fingerprint>, bool), TransferError> {
    let record = read_record(transfer.source_root, transfer.target_root, transfer.journal, cancel)?;
    if record.source != transfer.source || record.target != transfer.target {
        return Err(TransferError::Invalid);
    }
    Ok((record.expected, record.receipt, record.committed))
}

pub(crate) struct TransferDescription {
    pub source: String,
    pub target: String,
    pub committed: bool,
    expected: Fingerprint,
    receipt: Option<Fingerprint>,
}

impl TransferDescription {
    pub(crate) fn resumable(&self) -> bool {
        !self.committed && self.receipt.is_some()
    }

    pub(crate) fn reverses(&self, original: &Self) -> bool {
        original.committed
            && original.receipt == Some(self.expected)
            && self.source == original.target
            && self.target == original.source
    }
}

pub(crate) fn describe_transfer(
    source_root: &Path,
    target_root: &Path,
    journal: &str,
) -> Result<TransferDescription, TransferError> {
    read_record(source_root, target_root, journal, &AtomicBool::new(false))
}

fn read_record(
    from: &Path,
    to: &Path,
    journal: &str,
    cancel: &AtomicBool,
) -> Result<TransferDescription, TransferError> {
    cancelled(cancel)?;
    let mut log = open_existing_file(from, journal)
        .map_err(TransferError::Path)?;
    parse_record(from, to, &read_log(log.reader())?)
}

fn read_log(log: &mut std::fs::File) -> Result<Vec<u8>, TransferError> {
    let mut bytes = Vec::new();
    log.take((LIMIT + 1) as u64).read_to_end(&mut bytes)
        .map_err(TransferError::Journal)?;
    if bytes.len() > LIMIT {
        return Err(TransferError::Invalid);
    }
    Ok(bytes)
}

fn parse_record(from: &Path, to: &Path, bytes: &[u8]) -> Result<TransferDescription, TransferError> {
    let mut rows = bytes.split_inclusive(|&byte| byte == b'\n')
        .filter(|row| row.ends_with(b"\n"))
        .map(|row| serde_json::from_slice::<Record>(row).map_err(|_| TransferError::Invalid));
    let Some(Record::Intent { version: 1, source_root, target_root, source, target, expected }) = rows.next().transpose()? else {
        return Err(TransferError::Invalid);
    };
    if from.to_str() != Some(&source_root)
        || to.to_str() != Some(&target_root)
        || windows_relative_path(&source).is_err()
        || windows_relative_path(&target).is_err()
    {
        return Err(TransferError::Invalid);
    }
    let receipt = match rows.next().transpose()? {
        Some(Record::Verified { target })
            if target.size == expected.size && target.sha256 == expected.sha256 => Some(target),
        None => None,
        _ => return Err(TransferError::Invalid),
    };
    let committed = match rows.next().transpose()? {
        Some(Record::Committed) if receipt.is_some() => true,
        None => false,
        _ => return Err(TransferError::Invalid),
    };
    if rows.next().is_some() {
        return Err(TransferError::Invalid);
    }
    Ok(TransferDescription { source, target, committed, expected, receipt })
}

fn observe(root: &Path, relative: &str, cancel: &AtomicBool) -> Result<Option<Fingerprint>, TransferError> {
    let normalized = windows_relative_path(relative).map_err(|_| TransferError::Invalid)?;
    match open_existing_file(root, relative) {
        Ok(mut file) => file.fingerprint(cancel).map(Some).map_err(TransferError::Verification),
        Err(ExistingPathError::Io { path, source })
            if source.kind() == io::ErrorKind::NotFound && path == root.join(normalized) => Ok(None),
        Err(error) => Err(TransferError::Path(error)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;
    use std::fs;

    #[test]
    fn journalled_transfer_keeps_source_until_copy_and_detects_torn_commit() {
        let from = TestDirectory::new();
        let to = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        let transfer = Transfer {
            source_root: &from.0, source: "source.mkv",
            target_root: &to.0, target: "target.mkv", journal: "transfer.jsonl",
        };
        fs::write(from.0.join(transfer.source), b"source").unwrap();
        let expected = open_existing_file(&from.0, transfer.source).unwrap().fingerprint(&cancel).unwrap();
        assert!(matches!(move_verified(transfer, &expected, &AtomicBool::new(true)),
            Err(TransferError::Verification(FingerprintError::Cancelled))));
        assert!(!from.0.join(transfer.journal).exists());
        fs::write(to.0.join(transfer.target), b"occupied").unwrap();
        assert!(matches!(move_verified(transfer, &expected, &cancel),
            Err(TransferError::Copy(PublishError::Path(ExistingPathError::DestinationExists(_))))));
        assert_eq!(fs::read(from.0.join(transfer.source)).unwrap(), b"source");
        assert_eq!(fs::read(to.0.join(transfer.target)).unwrap(), b"occupied");
        assert_eq!(inspect_transfer(transfer, &cancel).unwrap(), TransferState::Conflict);
        fs::remove_file(to.0.join(transfer.target)).unwrap();
        assert_eq!(inspect_transfer(transfer, &cancel).unwrap(), TransferState::SourceRetained);
        let transfer = Transfer { journal: "second-transfer.jsonl", ..transfer };
        move_verified(transfer, &expected, &cancel).unwrap();
        assert!(!from.0.join(transfer.source).exists());
        assert_eq!(fs::read(to.0.join(transfer.target)).unwrap(), b"source");
        assert_eq!(inspect_transfer(transfer, &cancel).unwrap(), TransferState::Committed);
        let log = from.0.join(transfer.journal);
        let mut bytes = fs::read(&log).unwrap();
        bytes.pop();
        fs::write(log, bytes).unwrap();
        assert_eq!(inspect_transfer(transfer, &cancel).unwrap(), TransferState::SourceRemoved);
        resume_transfer(transfer, &cancel).unwrap();
        assert_eq!(inspect_transfer(transfer, &cancel).unwrap(), TransferState::Committed);
        resume_transfer(transfer, &cancel).unwrap();
        let wrong_root = Transfer { target_root: &from.0, ..transfer };
        assert!(matches!(inspect_transfer(wrong_root, &cancel), Err(TransferError::Invalid)));
    }

    #[test]
    fn recovery_removes_source_only_when_durable_copy_receipt_matches() {
        let from = TestDirectory::new();
        let to = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        let transfer = Transfer {
            source_root: &from.0, source: "source.mkv",
            target_root: &to.0, target: "target.mkv", journal: "transfer.jsonl",
        };
        let source = from.0.join(transfer.source);
        let target = to.0.join(transfer.target);
        fs::write(&source, b"source").unwrap();
        let expected = open_existing_file(&from.0, transfer.source).unwrap().fingerprint(&cancel).unwrap();
        let mut journal = OpenOptions::new().write(true).create_new(true)
            .open(from.0.join(transfer.journal)).unwrap();
        append(&mut journal, &Record::Intent {
            version: 1,
            source_root: from.0.to_str().unwrap().to_owned(),
            target_root: to.0.to_str().unwrap().to_owned(),
            source: transfer.source.to_owned(),
            target: transfer.target.to_owned(),
            expected,
        }).unwrap();
        drop(journal);
        copy_verified(&from.0, transfer.source, &to.0, transfer.target, &expected, &cancel).unwrap();
        assert!(matches!(resume_transfer(transfer, &cancel), Err(TransferError::RecoveryConflict)));
        assert!(source.exists());

        let mut log = OpenOptions::new().append(true).open(from.0.join(transfer.journal)).unwrap();
        let receipt = open_existing_file(&to.0, transfer.target).unwrap().fingerprint(&cancel).unwrap();
        append(&mut log, &Record::Verified { target: receipt }).unwrap();
        drop(log);
        assert_eq!(inspect_transfer(transfer, &cancel).unwrap(), TransferState::CopyVerified);
        fs::write(&target, b"edited").unwrap();
        assert!(matches!(resume_transfer(transfer, &cancel),
            Err(TransferError::Verification(FingerprintError::Conflict))));
        assert_eq!(fs::read(&source).unwrap(), b"source");
        assert_eq!(fs::read(&target).unwrap(), b"edited");

        fs::write(&target, b"source").unwrap();
        resume_transfer(transfer, &cancel).unwrap();
        assert!(!source.exists());
        assert_eq!(fs::read(&target).unwrap(), b"source");
        assert_eq!(inspect_transfer(transfer, &cancel).unwrap(), TransferState::Committed);
    }

    #[test]
    fn undo_transfer_preserves_conflicts_and_records_reverse_move() {
        let from = TestDirectory::new();
        let to = TestDirectory::new();
        let cancel = AtomicBool::new(false);
        let transfer = Transfer {
            source_root: &from.0,
            source: "source",
            target_root: &to.0,
            target: "target",
            journal: "transfer.jsonl",
        };
        let original = from.0.join(transfer.source);
        let copied = to.0.join(transfer.target);
        fs::write(&original, b"video").unwrap();
        let expected = open_existing_file(&from.0, transfer.source).unwrap().fingerprint(&cancel).unwrap();
        move_verified(transfer, &expected, &cancel).unwrap();

        fs::write(&original, b"collision").unwrap();
        assert!(matches!(undo_transfer(transfer, "undo.jsonl", &cancel), Err(TransferError::UndoConflict)));
        assert_eq!(fs::read(&original).unwrap(), b"collision");
        assert_eq!(fs::read(&copied).unwrap(), b"video");
        fs::remove_file(&original).unwrap();
        fs::write(&copied, b"other").unwrap();
        assert!(matches!(undo_transfer(transfer, "undo.jsonl", &cancel), Err(TransferError::UndoConflict)));
        assert!(!original.exists());
        assert!(!to.0.join("undo.jsonl").exists());
        fs::write(&copied, b"video").unwrap();

        undo_transfer(transfer, "undo.jsonl", &cancel).unwrap();
        assert_eq!(fs::read(&original).unwrap(), b"video");
        assert!(!copied.exists());
        assert!(from.0.join(transfer.journal).exists());
        assert_eq!(inspect_transfer(Transfer {
            source_root: &to.0, source: "target", target_root: &from.0,
            target: "source", journal: "undo.jsonl",
        }, &cancel).unwrap(), TransferState::Committed);
        assert!(matches!(undo_transfer(transfer, "another.jsonl", &cancel), Err(TransferError::UndoConflict)));
    }

    #[test]
    #[ignore = "requires a writable test directory on a second NTFS volume"]
    fn transfer_between_distinct_windows_volumes() {
        let path = std::path::PathBuf::from(
            std::env::var_os("MEDIASIST_TEST_SECOND_VOLUME").expect("set second test root"),
        );
        super::super::inspect_root(&path).expect("trusted second test root");
        let from = TestDirectory::new();
        let to = TestDirectory::new_in(&path);
        let cancel = AtomicBool::new(false);
        fs::write(from.0.join("source"), b"cross-volume").unwrap();
        fs::write(to.0.join("probe"), b"probe").unwrap();
        let expected = open_existing_file(&from.0, "source").unwrap().fingerprint(&cancel).unwrap();
        let target_identity = open_existing_file(&to.0, "probe").unwrap().identity();
        assert_ne!(expected.identity.volume_serial, target_identity.volume_serial);
        let transfer = Transfer {
            source_root: &from.0, source: "source",
            target_root: &to.0, target: "target", journal: "transfer.jsonl",
        };
        move_verified(transfer, &expected, &cancel).unwrap();
        assert_eq!(inspect_transfer(transfer, &cancel).unwrap(), TransferState::Committed);
        assert!(!from.0.join("source").exists());
        assert_eq!(fs::read(to.0.join("target")).unwrap(), b"cross-volume");
        undo_transfer(transfer, "undo.jsonl", &cancel).unwrap();
        assert_eq!(fs::read(from.0.join("source")).unwrap(), b"cross-volume");
        assert!(!to.0.join("target").exists());
    }
}
