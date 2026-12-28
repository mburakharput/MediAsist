use crate::file_safety::{ExistingPathError, inspect_existing, windows_relative_path};
use std::{collections::HashMap, io, path::{Path, PathBuf}};

#[derive(Debug)]
pub struct RenameEntry {
    pub source: String,
    pub target: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PlanIssue {
    UnsafeSource,
    UnsafeTarget,
    MissingSource,
    DuplicateTarget,
    ExistingTarget,
    BlockedParent,
    TargetTooLong,
}

fn absent(error: &ExistingPathError) -> bool {
    matches!(
        error,
        ExistingPathError::Io { source, .. } if source.kind() == io::ErrorKind::NotFound
    )
}

fn key(path: &Path) -> Option<String> {
    path.to_str().map(str::to_uppercase)
}

fn validate_parent(root: &Path, target: &Path) -> Result<(), PlanIssue> {
    let mut prefix = PathBuf::new();
    for part in target.parent().into_iter().flat_map(Path::components) {
        prefix.push(part.as_os_str());
        let relative = prefix.to_str().ok_or(PlanIssue::UnsafeTarget)?;
        match inspect_existing(root, relative) {
            Ok(info) if info.is_dir() => {}
            Err(ref error) if absent(error) => return Ok(()),
            Ok(_) => return Err(PlanIssue::BlockedParent),
            Err(_) => return Err(PlanIssue::UnsafeTarget),
        }
    }
    Ok(())
}

/// Validates a plan without changing the filesystem. Paths are relative to
/// one trusted local root. Commit must independently revalidate the plan.
pub fn check_rename_plan(root: &Path, entries: &[RenameEntry]) -> Vec<Vec<PlanIssue>> {
    let targets: Vec<_> = entries.iter().map(|entry| windows_relative_path(&entry.target)).collect();
    let mut counts = HashMap::new();
    for target in targets.iter().filter_map(|target| target.as_ref().ok()) {
        if let Some(key) = key(target) {
            *counts.entry(key).or_insert(0usize) += 1;
        }
    }

    entries.iter().zip(targets).map(|(entry, target)| {
        let mut issues = Vec::new();
        let source = windows_relative_path(&entry.source);
        match inspect_existing(root, &entry.source) {
            Ok(info) if info.is_file() => {}
            Ok(_) => issues.push(PlanIssue::MissingSource),
            Err(ref error) if absent(error) => issues.push(PlanIssue::MissingSource),
            Err(_) => issues.push(PlanIssue::UnsafeSource),
        }
        let Ok(target) = target else {
            issues.push(PlanIssue::UnsafeTarget);
            return issues;
        };
        if key(&target).and_then(|key| counts.get(&key)).is_some_and(|count| *count > 1) {
            issues.push(PlanIssue::DuplicateTarget);
        }
        let target_text = target.to_str().expect("validated target is Unicode");
        match validate_parent(root, &target) {
            Err(error) => issues.push(error),
            Ok(()) => match inspect_existing(root, target_text) {
                Ok(_) if source.as_ref().ok().and_then(|p| key(p)) != key(&target) => {
                    issues.push(PlanIssue::ExistingTarget);
                }
                Ok(_) => {}
                Err(ref error) if absent(error) => {}
                Err(_) => issues.push(PlanIssue::UnsafeTarget),
            },
        }
        let component_too_long = target.components().any(|c| c.as_os_str().to_string_lossy().chars().count() > 240);
        if component_too_long || root.join(&target).as_os_str().to_string_lossy().chars().count() > 1000 {
            issues.push(PlanIssue::TargetTooLong);
        }
        issues
    }).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;
    use std::fs;

    #[test]
    fn planning_reports_conflicts_and_leaves_directory_unchanged() {
        let root = TestDirectory::new();
        fs::write(root.0.join("source.mkv"), b"source").unwrap();
        fs::write(root.0.join("occupied.mkv"), b"occupied").unwrap();
        let entries = [
            ("source.mkv", "yet/missing.mkv"),
            ("source.mkv", "OCCUPIED.mkv"),
            ("missing.mkv", "occupied.mkv"),
            ("source.mkv", "occupied.mkv/child.mkv"),
            ("source.mkv", "../escape.mkv"),
            ("source.mkv", "source.mkv"),
        ].map(|(source, target)| RenameEntry { source: source.into(), target: target.into() });
        let issues = check_rename_plan(&root.0, &entries);
        assert_eq!(issues, [
            vec![],
            vec![PlanIssue::DuplicateTarget, PlanIssue::ExistingTarget],
            vec![PlanIssue::MissingSource, PlanIssue::DuplicateTarget, PlanIssue::ExistingTarget],
            vec![PlanIssue::BlockedParent],
            vec![PlanIssue::UnsafeTarget],
            vec![],
        ]);
        assert_eq!(fs::read(root.0.join("occupied.mkv")).unwrap(), b"occupied");
        assert!(!root.0.join("yet").exists());
    }
}
