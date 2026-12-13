use super::{PlanIssue, RenameEntry, check_rename_plan};
use crate::file_safety::{
    ExistingPathError, Fingerprint, FingerprintError, check_destination, ensure_destination_parent,
    journal::{JournalError, publish_with_journal, undo_published},
    open_existing_file, windows_relative_path,
};
use std::{
    collections::HashSet,
    path::Path,
    sync::atomic::{AtomicBool, Ordering},
};

pub struct BatchItem {
    pub rename: RenameEntry,
    pub expected: Fingerprint,
    pub journal: String,
    pub rollback_journal: String,
}

#[derive(Debug)]
pub struct RollbackFailure {
    pub index: usize,
    pub error: JournalError,
}

#[derive(Debug)]
pub enum BatchError {
    InvalidPlan(Vec<Vec<PlanIssue>>),
    DuplicatePath(usize),
    Path { index: usize, error: ExistingPathError },
    Verification { index: usize, error: FingerprintError },
    Apply {
        index: usize,
        error: JournalError,
        rollback_failures: Vec<RollbackFailure>,
    },
}

fn path_key(value: &str) -> Option<String> {
    windows_relative_path(value)
        .ok()?
        .to_str()
        .map(str::to_uppercase)
}

/// Applies a reviewed batch in a trusted local tree, creating missing target
/// parents after preflight. A failed batch rolls completed moves back in
/// reverse order. Journals and newly created directories are retained.
pub fn execute_batch(
    root: &Path,
    items: &[BatchItem],
    cancel: &AtomicBool,
) -> Result<(), BatchError> {
    let entries: Vec<_> = items.iter().map(|item| RenameEntry {
        source: item.rename.source.clone(),
        target: item.rename.target.clone(),
    }).collect();
    let issues = check_rename_plan(root, &entries);
    if issues.iter().any(|row| !row.is_empty()) {
        return Err(BatchError::InvalidPlan(issues));
    }
    let mut names = HashSet::new();
    let mut active = Vec::new();
    for (index, item) in items.iter().enumerate() {
        let source = path_key(&item.rename.source).expect("validated source");
        let target = path_key(&item.rename.target).expect("validated target");
        if !names.insert(source.clone()) {
            return Err(BatchError::DuplicatePath(index));
        }
        if windows_relative_path(&item.rename.source) == windows_relative_path(&item.rename.target) {
            continue;
        }
        if !names.insert(target) {
            return Err(BatchError::DuplicatePath(index));
        }
        active.push(index);
    }
    for &index in &active {
        let item = &items[index];
        for path in [&item.journal, &item.rollback_journal] {
            check_destination(root, path).map_err(|error| BatchError::Path { index, error })?;
        }
        for journal in [&item.journal, &item.rollback_journal] {
            if !names.insert(path_key(journal).expect("validated journal")) {
                return Err(BatchError::DuplicatePath(index));
            }
        }
        let mut file = open_existing_file(root, &item.rename.source)
            .map_err(|error| BatchError::Path { index, error })?;
        file.verify_fingerprint(&item.expected, cancel)
            .map_err(|error| BatchError::Verification { index, error })?;
    }
    for &index in &active {
        let target = windows_relative_path(&items[index].rename.target).expect("validated target");
        if target.ancestors().skip(1).filter_map(Path::to_str)
            .any(|parent| names.contains(&parent.to_uppercase()))
        {
            return Err(BatchError::DuplicatePath(index));
        }
    }
    for &index in &active {
        if cancel.load(Ordering::Relaxed) {
            return Err(BatchError::Verification { index, error: FingerprintError::Cancelled });
        }
        ensure_destination_parent(root, &items[index].rename.target)
            .map_err(|error| BatchError::Path { index, error })?;
    }
    apply_checked(root, items, &active, cancel, |_| {})
}

fn apply_checked(
    root: &Path,
    items: &[BatchItem],
    active: &[usize],
    cancel: &AtomicBool,
    mut committed: impl FnMut(usize),
) -> Result<(), BatchError> {
    let mut completed: Vec<usize> = Vec::new();
    for &index in active {
        let item = &items[index];
        if let Err(error) = publish_with_journal(
            root, &item.journal, &item.rename.source, &item.rename.target, &item.expected, cancel,
        ) {
            if matches!(error, JournalError::CommitRecord(_)) {
                completed.push(index);
            }
            let rollback_cancel = AtomicBool::new(false);
            let failures = completed.into_iter().rev().filter_map(|index| {
                let item = &items[index];
                undo_published(root, &item.journal, &item.rollback_journal, &rollback_cancel)
                    .err().map(|error| RollbackFailure { index, error })
            }).collect();
            return Err(BatchError::Apply { index, error, rollback_failures: failures });
        }
        completed.push(index);
        committed(index);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;
    use std::fs;

    fn item(root: &Path, index: u8) -> BatchItem {
        let source = format!("source{index}");
        fs::write(root.join(&source), [index]).unwrap();
        let expected = open_existing_file(root, &source).unwrap()
            .fingerprint(&AtomicBool::new(false)).unwrap();
        BatchItem {
            rename: RenameEntry { source, target: format!("target{index}") },
            expected,
            journal: format!("move{index}.log"),
            rollback_journal: format!("undo{index}.log"),
        }
    }

    #[test]
    fn batch_rejects_changed_source_before_moving_any_file() {
        let root = TestDirectory::new();
        let items = [item(&root.0, 1), item(&root.0, 2)];
        fs::write(root.0.join("source2"), [3]).unwrap();
        assert!(matches!(
            execute_batch(&root.0, &items, &AtomicBool::new(false)),
            Err(BatchError::Verification { index: 1, error: FingerprintError::Conflict })
        ));
        assert_eq!(fs::read(root.0.join("source1")).unwrap(), [1]);
        assert!(!root.0.join("move1.log").exists());
    }

    #[test]
    fn failed_batch_rolls_back_and_preserves_late_target() {
        let root = TestDirectory::new();
        let items = [item(&root.0, 1), item(&root.0, 2)];
        let target = root.0.join("target2");
        let error = apply_checked(&root.0, &items, &[0, 1], &AtomicBool::new(false), |index| {
            if index == 0 {
                fs::write(&target, b"late").unwrap();
            }
        }).unwrap_err();
        assert!(matches!(
            error, BatchError::Apply { index: 1, rollback_failures, .. } if rollback_failures.is_empty()
        ));
        assert_eq!(fs::read(root.0.join("source1")).unwrap(), [1]);
        assert_eq!(fs::read(root.0.join("source2")).unwrap(), [2]);
        assert_eq!(fs::read(target).unwrap(), b"late");
        assert!(!root.0.join("target1").exists());
        assert!(root.0.join("undo1.log").is_file());
    }

    #[test]
    fn batch_success_keeps_committed_journals() {
        let root = TestDirectory::new();
        let items = [item(&root.0, 1), item(&root.0, 2)];
        execute_batch(&root.0, &items, &AtomicBool::new(false)).unwrap();
        for index in [1, 2] {
            assert_eq!(fs::read(root.0.join(format!("target{index}"))).unwrap(), [index]);
            assert!(!root.0.join(format!("source{index}")).exists());
            assert!(root.0.join(format!("move{index}.log")).is_file());
            assert!(!root.0.join(format!("undo{index}.log")).exists());
        }
    }

    #[test]
    fn batch_creates_nested_target_parents_after_preflight() {
        let root = TestDirectory::new();
        let mut items = [item(&root.0, 1), item(&root.0, 2)];
        items[0].rename.target = "new/season/target1".into();
        items[1].rename.target = "new/season/target2".into();
        execute_batch(&root.0, &items, &AtomicBool::new(false)).unwrap();
        assert_eq!(fs::read(root.0.join("new/season/target1")).unwrap(), [1]);
        assert_eq!(fs::read(root.0.join("new/season/target2")).unwrap(), [2]);
    }

    #[test]
    fn batch_rejects_file_that_would_also_be_a_target_directory() {
        let root = TestDirectory::new();
        let mut items = [item(&root.0, 1), item(&root.0, 2)];
        items[0].rename.target = "new".into();
        items[1].rename.target = "new/target2".into();
        assert!(matches!(
            execute_batch(&root.0, &items, &AtomicBool::new(false)),
            Err(BatchError::DuplicatePath(1))
        ));
        assert!(!root.0.join("new").exists());
        assert!(root.0.join("source1").exists());
        assert!(root.0.join("source2").exists());
    }

    #[test]
    #[ignore = "requires MEDIASIST_TEST_PYTHON and MEDIASIST_TEST_LEGACY_FILES"]
    fn nested_batch_matches_legacy_windows_execution() {
        let rust = TestDirectory::new();
        let python = TestDirectory::new();
        let mut items = [item(&rust.0, 1), item(&rust.0, 2)];
        for index in [1, 2] {
            fs::write(python.0.join(format!("source{index}")), [index]).unwrap();
            items[usize::from(index - 1)].rename.target = format!("new/season/target{index}");
        }
        execute_batch(&rust.0, &items, &AtomicBool::new(false)).unwrap();
        let executable = std::env::var_os("MEDIASIST_TEST_PYTHON").expect("set Python path");
        let legacy = std::env::var_os("MEDIASIST_TEST_LEGACY_FILES").expect("set legacy path");
        let output = std::process::Command::new(executable)
            .args([
                "-I", "-B", "-c",
                "import sys\nfrom pathlib import Path\nsys.path.insert(0, sys.argv[1])\nfrom Profiller import execute\nr=Path(sys.argv[2])\nexecute([(r/f'source{i}',r/f'new/season/target{i}') for i in (1,2)],r/'journals')",
            ])
            .arg(legacy)
            .arg(&python.0)
            .output()
            .unwrap();
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        for item in items {
            assert!(!rust.0.join(&item.rename.source).exists());
            assert!(!python.0.join(&item.rename.source).exists());
            assert_eq!(
                fs::read(rust.0.join(&item.rename.target)).unwrap(),
                fs::read(python.0.join(&item.rename.target)).unwrap()
            );
        }
    }

    #[test]
    fn cancelled_batch_reports_rollback_conflict_without_overwriting() {
        let root = TestDirectory::new();
        let items = [item(&root.0, 1), item(&root.0, 2)];
        let cancel = AtomicBool::new(false);
        let result = apply_checked(&root.0, &items, &[0, 1], &cancel, |_| {
            fs::write(root.0.join("source1"), b"late").unwrap();
            cancel.store(true, Ordering::Relaxed);
        });
        assert!(matches!(
            result, Err(BatchError::Apply { index: 1, rollback_failures, .. })
                if rollback_failures.len() == 1 && rollback_failures[0].index == 0
        ));
        assert_eq!(fs::read(root.0.join("source1")).unwrap(), b"late");
        assert_eq!(fs::read(root.0.join("target1")).unwrap(), [1]);
        assert_eq!(fs::read(root.0.join("source2")).unwrap(), [2]);
        assert!(root.0.join("move1.log").is_file());
    }
}
