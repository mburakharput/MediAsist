use std::{
    fs::{self, Metadata},
    io,
    path::{Component, Path, PathBuf},
};

#[cfg(windows)]
#[path = "file_safety/windows_handle.rs"]
mod windows_handle;
#[cfg(windows)]
#[path = "file_safety/journal.rs"]
pub mod journal;
#[cfg(windows)]
#[path = "file_safety/transfer.rs"]
pub mod transfer;
#[cfg(windows)]
pub use windows_handle::{
    FileIdentity, Fingerprint, FingerprintError, OpenedFile, PublishError, check_destination,
    copy_verified, open_existing_file, publish_bytes, publish_prepared,
};
#[cfg(windows)]
pub(crate) use windows_handle::ensure_destination_parent;
#[cfg(all(windows, not(debug_assertions)))]
pub(crate) use windows_handle::open_containing_directories;
#[cfg(windows)]
pub(crate) use windows_handle::open_parent;
#[cfg(windows)]
#[allow(unused_imports)]
pub(crate) use windows_handle::{lock_owned_file, remove_verified, replace_owned_bytes};

#[derive(Debug, PartialEq, Eq)]
pub enum RelativePathError {
    EmptyComponent,
    Traversal,
    InvalidCharacter,
    TrailingDotOrSpace,
    ReservedDevice,
}

#[derive(Debug, PartialEq, Eq)]
pub enum ArchiveMemberError {
    Link,
    Encrypted,
    Path(RelativePathError),
}

/// Validates a ZIP entry after the caller has read its header. The entry's
/// type and encryption flags come from the archive parser.
pub fn archive_member_path(
    name: &str,
    directory: bool,
    link: bool,
    encrypted: bool,
) -> Result<PathBuf, ArchiveMemberError> {
    if link {
        return Err(ArchiveMemberError::Link);
    }
    if encrypted {
        return Err(ArchiveMemberError::Encrypted);
    }
    let name = if directory {
        name.strip_suffix(['/', '\\']).unwrap_or(name)
    } else {
        name
    };
    windows_relative_path(name).map_err(ArchiveMemberError::Path)
}

/// Validates a relative Windows path before joining it to a trusted directory.
/// Filesystem containment and reparse points must be checked separately.
pub fn windows_relative_path(value: &str) -> Result<PathBuf, RelativePathError> {
    let mut path = PathBuf::new();
    for component in value.split(['/', '\\']) {
        if component.is_empty() {
            return Err(RelativePathError::EmptyComponent);
        }
        if matches!(component, "." | "..") {
            return Err(RelativePathError::Traversal);
        }
        if component
            .chars()
            .any(|ch| ch <= '\u{1f}' || matches!(ch, '<' | '>' | ':' | '"' | '|' | '?' | '*'))
        {
            return Err(RelativePathError::InvalidCharacter);
        }
        if component.ends_with(['.', ' ']) {
            return Err(RelativePathError::TrailingDotOrSpace);
        }
        let stem = component
            .split('.')
            .next()
            .expect("nonempty component")
            .trim_end_matches(' ')
            .to_ascii_uppercase();
        let device_number = stem
            .strip_prefix("COM")
            .or_else(|| stem.strip_prefix("LPT"));
        if matches!(
            stem.as_str(),
            "CON" | "PRN" | "AUX" | "NUL" | "CONIN$" | "CONOUT$"
        ) || device_number.is_some_and(|n| {
            matches!(n, "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "¹" | "²" | "³")
        }) {
            return Err(RelativePathError::ReservedDevice);
        }
        path.push(component);
    }
    Ok(path)
}

#[derive(Debug)]
pub enum ExistingPathError {
    Relative(RelativePathError),
    InvalidRoot,
    Redirect(PathBuf),
    DestinationExists(PathBuf),
    Io { path: PathBuf, source: io::Error },
}

#[cfg(windows)]
pub(crate) fn win_long_path(path: &Path) -> PathBuf {
    let raw = path.as_os_str().to_string_lossy();
    if raw.starts_with(r"\\?\") || raw.chars().count() < 240 {
        return path.to_owned();
    }
    if let Some(unc) = raw.strip_prefix(r"\\") {
        PathBuf::from(format!(r"\\?\UNC\{}", unc.replace('/', r"\")))
    } else if path.is_absolute() {
        PathBuf::from(format!(r"\\?\{}", raw.replace('/', r"\")))
    } else {
        path.to_owned()
    }
}

fn checked_metadata(path: &Path) -> Result<Metadata, ExistingPathError> {
    #[cfg(windows)]
    let meta_path = win_long_path(path);
    #[cfg(not(windows))]
    let meta_path = path;
    let metadata = fs::symlink_metadata(&meta_path).map_err(|source| ExistingPathError::Io {
        path: path.to_owned(),
        source,
    })?;
    if metadata.file_type().is_symlink() {
        return Err(ExistingPathError::Redirect(path.to_owned()));
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if is_reparse_point(metadata.file_attributes()) {
            return Err(ExistingPathError::Redirect(path.to_owned()));
        }
    }
    Ok(metadata)
}

#[cfg(windows)]
fn is_reparse_point(attributes: u32) -> bool {
    const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
    attributes & FILE_ATTRIBUTE_REPARSE_POINT != 0
}

fn check_root(root: &Path) -> Result<(), ExistingPathError> {
    if !root.is_absolute()
        || root.components().any(|part| matches!(part, Component::ParentDir))
    {
        return Err(ExistingPathError::InvalidRoot);
    }
    #[cfg(windows)]
    if !matches!(
        root.components().next(),
        Some(Component::Prefix(prefix)) if matches!(prefix.kind(), std::path::Prefix::Disk(_))
    ) {
        return Err(ExistingPathError::InvalidRoot);
    }
    Ok(())
}

/// Inspects an existing path and rejects redirections observed along it.
/// The returned metadata can become stale. Do not use this check as authorization
/// for a later write or move.
pub fn inspect_existing(root: &Path, relative: &str) -> Result<Metadata, ExistingPathError> {
    let relative = windows_relative_path(relative).map_err(ExistingPathError::Relative)?;
    let (mut path, mut metadata) = inspect_root(root)?;
    for part in relative.components() {
        path.push(part.as_os_str());
        metadata = checked_metadata(&path)?;
    }
    Ok(metadata)
}

pub(crate) fn inspect_root(root: &Path) -> Result<(PathBuf, Metadata), ExistingPathError> {
    check_root(root)?;
    let mut path = PathBuf::new();
    for part in root.components() {
        path.push(part.as_os_str());
        if !matches!(part, Component::Prefix(_)) && !checked_metadata(&path)?.is_dir() {
            return Err(ExistingPathError::InvalidRoot);
        }
    }
    let metadata = checked_metadata(&path)?;
    Ok((path, metadata))
}

#[cfg(test)]
pub(crate) mod tests {
    use super::{ExistingPathError, RelativePathError::*, inspect_existing, windows_relative_path};
    use std::{
        fs,
        path::PathBuf,
        sync::atomic::{AtomicU64, Ordering},
        time::{SystemTime, UNIX_EPOCH},
    };

    #[test]
    fn archive_member_rules_match_shared_legacy_cases() {
        #[derive(serde::Deserialize)]
        struct Case {
            name: String,
            directory: bool,
            link: bool,
            encrypted: bool,
            expected: Option<String>,
        }
        let cases: Vec<Case> = serde_json::from_str(include_str!(
            "../../contracts/v1/archive_member_safety.fixture.json"
        ))
        .unwrap();
        for case in cases {
            let actual = super::archive_member_path(
                &case.name,
                case.directory,
                case.link,
                case.encrypted,
            );
            assert_eq!(
                actual.ok(),
                case.expected.as_deref().map(|name| name.split('/').collect()),
                "{:?}",
                case.name
            );
        }
    }

    pub(crate) struct TestDirectory(pub(crate) PathBuf);

    impl TestDirectory {
        pub(crate) fn new() -> Self {
            Self::new_in(&std::env::current_dir().unwrap())
        }

        pub(crate) fn new_in(root: &std::path::Path) -> Self {
            let stamp = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos();
            // Windows clock ticks can be shared by parallel test threads.
            // Allocate a distinct sequence number and never reuse an existing directory.
            static NEXT_ID: AtomicU64 = AtomicU64::new(0);
            loop {
                let id = NEXT_ID.fetch_add(1, Ordering::Relaxed);
                let path = root.join(format!(
                    ".mediasist-path-test-{}-{stamp}-{id}", std::process::id()
                ));
                match fs::create_dir(&path) {
                    Ok(()) => return Self(path),
                    Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => continue,
                    Err(error) => panic!("cannot create test directory {path:?}: {error}"),
                }
            }
        }
    }

    impl Drop for TestDirectory {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn parallel_test_directories_are_unique_and_isolated() {
        use std::{collections::HashSet, sync::Barrier, thread};

        let root = TestDirectory::new();
        let barrier = Barrier::new(8);
        let directories = thread::scope(|scope| {
            let handles: Vec<_> = (0..8).map(|worker| {
                let root = &root.0;
                let barrier = &barrier;
                scope.spawn(move || {
                    barrier.wait();
                    (0..16).map(|index| {
                        let directory = TestDirectory::new_in(root);
                        let value = format!("{worker}-{index}");
                        fs::write(directory.0.join("marker"), &value).unwrap();
                        (directory, value)
                    }).collect::<Vec<_>>()
                })
            }).collect();
            handles.into_iter().flat_map(|handle| handle.join().unwrap()).collect::<Vec<_>>()
        });
        assert_eq!(directories.len(), 128);
        let paths: HashSet<_> = directories.iter().map(|(directory, _)| &directory.0).collect();
        assert_eq!(paths.len(), directories.len());
        for (directory, value) in &directories {
            assert_eq!(fs::read_to_string(directory.0.join("marker")).unwrap(), *value);
        }
        drop(paths);
        drop(directories);
        assert_eq!(fs::read_dir(&root.0).unwrap().count(), 0);
    }

    #[test]
    fn accepts_nested_unicode_names_without_rewriting_components() {
        let expected: PathBuf = ["Dizi", "Sezon 1", "Bölüm 01.srt"].iter().collect();
        assert_eq!(
            windows_relative_path("Dizi\\Sezon 1/Bölüm 01.srt"),
            Ok(expected)
        );
    }

    #[test]
    fn rejects_unsafe_windows_path_forms() {
        for (value, expected) in [
            ("", EmptyComponent),
            ("/file", EmptyComponent),
            ("\\\\server\\share", EmptyComponent),
            ("\\\\?\\C:\\file", EmptyComponent),
            ("dir//file", EmptyComponent),
            ("dir/", EmptyComponent),
            ("../file", Traversal),
            ("dir\\.\\file", Traversal),
            ("dir/../file", Traversal),
            ("C:file", InvalidCharacter),
            ("C:\\file", InvalidCharacter),
            ("file.srt:stream", InvalidCharacter),
            ("dir/fi\u{0}le", InvalidCharacter),
            ("dir./file", TrailingDotOrSpace),
            ("file. ", TrailingDotOrSpace),
            ("aux.txt", ReservedDevice),
            ("COM¹.txt", ReservedDevice),
            ("dir/LpT9 .txt", ReservedDevice),
            ("CONIN$", ReservedDevice),
        ] {
            assert_eq!(windows_relative_path(value), Err(expected), "{value:?}");
        }
    }

    #[test]
    fn inspects_existing_file_and_reports_missing_leaf() {
        let root = TestDirectory::new();
        fs::create_dir(root.0.join("nested")).unwrap();
        fs::write(root.0.join("nested").join("file.txt"), b"abc").unwrap();
        assert_eq!(inspect_existing(&root.0, "nested/file.txt").unwrap().len(), 3);
        assert!(matches!(
            inspect_existing(&root.0, "nested/missing.txt"),
            Err(ExistingPathError::Io { source, .. })
                if source.kind() == std::io::ErrorKind::NotFound
        ));
        assert!(matches!(
            inspect_existing(&root.0, "../other"),
            Err(ExistingPathError::Relative(Traversal))
        ));
    }

    #[cfg(windows)]
    #[test]
    fn identifies_windows_reparse_attributes() {
        assert!(super::is_reparse_point(0x410));
        assert!(!super::is_reparse_point(0x10));
    }

    #[cfg(windows)]
    #[test]
    fn opened_file_keeps_identity_and_blocks_replacement() {
        use super::open_existing_file;
        use std::io::Read;

        let root = TestDirectory::new();
        let nested = root.0.join("nested");
        fs::create_dir(&nested).unwrap();
        let source = nested.join("source.txt");
        let alternate = nested.join("alternate.txt");
        fs::write(&source, b"original").unwrap();
        fs::write(&alternate, b"new").unwrap();

        let mut opened = open_existing_file(&root.0, "nested/source.txt").unwrap();
        let identity = opened.identity();
        let alternate_identity = open_existing_file(&root.0, "nested/alternate.txt")
            .unwrap()
            .identity();
        assert_ne!(identity, alternate_identity);
        assert!(fs::write(&source, b"overwrite").is_err());
        assert!(fs::rename(&source, nested.join("moved.txt")).is_err());
        assert!(fs::rename(&nested, root.0.join("moved")).is_err());
        let mut text = String::new();
        opened.reader().read_to_string(&mut text).unwrap();
        assert_eq!(text, "original");
        assert_eq!(opened.identity(), identity);
        drop(opened);

        fs::rename(&source, nested.join("moved.txt")).unwrap();
        assert_eq!(
            open_existing_file(&root.0, "nested/moved.txt").unwrap().identity(),
            identity
        );
    }

    #[cfg(windows)]
    #[test]
    fn fingerprint_matches_sha256_and_detects_same_size_edits() {
        use super::{FingerprintError, open_existing_file};
        use std::sync::atomic::AtomicBool;

        let root = TestDirectory::new();
        let path = root.0.join("source.txt");
        fs::write(&path, b"abc").unwrap();
        let cancel = AtomicBool::new(false);
        let mut opened = open_existing_file(&root.0, "source.txt").unwrap();
        let fingerprint = opened.fingerprint(&cancel).unwrap();
        assert_eq!(fingerprint.size, 3);
        assert_eq!(
            fingerprint.sha256,
            [
                0xba, 0x78, 0x16, 0xbf, 0x8f, 0x01, 0xcf, 0xea, 0x41, 0x41, 0x40,
                0xde, 0x5d, 0xae, 0x22, 0x23, 0xb0, 0x03, 0x61, 0xa3, 0x96, 0x17,
                0x7a, 0x9c, 0xb4, 0x10, 0xff, 0x61, 0xf2, 0x00, 0x15, 0xad,
            ]
        );
        opened.verify_fingerprint(&fingerprint, &cancel).unwrap();
        assert!(matches!(
            opened.fingerprint(&AtomicBool::new(true)),
            Err(FingerprintError::Cancelled)
        ));
        drop(opened);

        fs::write(&path, b"xyz").unwrap();
        let mut opened = open_existing_file(&root.0, "source.txt").unwrap();
        assert_eq!(opened.identity(), fingerprint.identity);
        assert!(matches!(
            opened.verify_fingerprint(&fingerprint, &cancel),
            Err(FingerprintError::Conflict)
        ));
    }

    #[cfg(windows)]
    #[test]
    fn destination_check_requires_parent_and_never_overwrites() {
        use super::check_destination;

        let root = TestDirectory::new();
        fs::create_dir(root.0.join("nested")).unwrap();
        fs::write(root.0.join("nested/occupied"), b"original").unwrap();
        assert!(check_destination(&root.0, "nested/free").is_ok());
        assert!(matches!(
            check_destination(&root.0, "nested/occupied"),
            Err(ExistingPathError::DestinationExists(path)) if path == root.0.join("nested/occupied")
        ));
        assert!(matches!(
            check_destination(&root.0, "missing/free"),
            Err(ExistingPathError::Io { .. })
        ));
        assert_eq!(fs::read(root.0.join("nested/occupied")).unwrap(), b"original");
        assert!(!root.0.join("nested/free").exists());
    }

    #[cfg(windows)]
    #[test]
    fn verified_copy_across_roots_keeps_sources_and_checks_content() {
        use super::{FingerprintError, PublishError, copy_verified, open_existing_file};
        use std::sync::atomic::AtomicBool;

        let source = TestDirectory::new();
        let target = TestDirectory::new();
        let source_file = source.0.join("video.mkv");
        let data = vec![41u8; 150_000];
        fs::write(&source_file, &data).unwrap();
        let cancel = AtomicBool::new(false);
        let expected = open_existing_file(&source.0, "video.mkv")
            .unwrap()
            .fingerprint(&cancel)
            .unwrap();
        fs::write(target.0.join("occupied.mkv"), b"existing").unwrap();
        assert!(matches!(
            copy_verified(&source.0, "video.mkv", &target.0, "occupied.mkv", &expected, &cancel),
            Err(PublishError::Path(ExistingPathError::DestinationExists(_)))
        ));
        assert!(matches!(
            copy_verified(&source.0, "video.mkv", &target.0, "cancelled.mkv", &expected, &AtomicBool::new(true)),
            Err(PublishError::Source(FingerprintError::Cancelled))
        ));
        fs::write(&source_file, vec![42u8; data.len()]).unwrap();
        assert!(matches!(
            copy_verified(&source.0, "video.mkv", &target.0, "stale.mkv", &expected, &cancel),
            Err(PublishError::Source(FingerprintError::Conflict))
        ));
        assert_eq!(fs::read_dir(&target.0).unwrap().count(), 1);
        assert_eq!(fs::read(target.0.join("occupied.mkv")).unwrap(), b"existing");
        fs::write(&source_file, &data).unwrap();
        copy_verified(&source.0, "video.mkv", &target.0, "copied.mkv", &expected, &cancel).unwrap();
        assert_eq!(fs::read(&source_file).unwrap(), data);
        assert_eq!(fs::read(target.0.join("copied.mkv")).unwrap(), data);
        assert_eq!(fs::read_dir(&target.0).unwrap().count(), 2);
    }

    #[cfg(windows)]
    #[test]
    fn publishes_verified_staging_file_and_preserves_conflicting_targets() {
        use super::{FingerprintError, PublishError, open_existing_file, publish_prepared};
        use std::sync::atomic::AtomicBool;

        let root = TestDirectory::new();
        fs::create_dir(root.0.join("out")).unwrap();
        fs::write(root.0.join("stage"), b"ready").unwrap();
        fs::write(root.0.join("out/occupied"), b"original").unwrap();
        let cancel = AtomicBool::new(false);
        let expected = open_existing_file(&root.0, "stage")
            .unwrap()
            .fingerprint(&cancel)
            .unwrap();

        assert!(matches!(
            publish_prepared(&root.0, "stage", "out/occupied", &expected, &cancel),
            Err(PublishError::Path(ExistingPathError::DestinationExists(_)))
        ));
        assert!(matches!(
            publish_prepared(
                &root.0, "stage", "out/new", &expected, &AtomicBool::new(true)
            ),
            Err(PublishError::Source(FingerprintError::Cancelled))
        ));
        fs::write(root.0.join("stage"), b"stale").unwrap();
        assert!(matches!(
            publish_prepared(&root.0, "stage", "out/new", &expected, &cancel),
            Err(PublishError::Source(FingerprintError::Conflict))
        ));
        assert_eq!(fs::read(root.0.join("out/occupied")).unwrap(), b"original");
        assert!(!root.0.join("out/new").exists());

        fs::write(root.0.join("stage"), b"ready").unwrap();
        publish_prepared(&root.0, "stage", "out/new", &expected, &cancel).unwrap();
        assert!(!root.0.join("stage").exists());
        assert_eq!(fs::read(root.0.join("out/new")).unwrap(), b"ready");
        assert_eq!(
            open_existing_file(&root.0, "out/new").unwrap().identity(),
            expected.identity
        );
    }

    #[cfg(windows)]
    #[test]
    #[ignore = "requires MEDIASIST_TEST_PYTHON and MEDIASIST_TEST_LEGACY_FILES"]
    fn staged_file_plan_matches_legacy_windows_publication() {
        use super::{open_existing_file, publish_prepared};
        use std::{process::Command, sync::atomic::AtomicBool};

        let python = std::env::var_os("MEDIASIST_TEST_PYTHON").expect("set Python path");
        let legacy = std::env::var_os("MEDIASIST_TEST_LEGACY_FILES").expect("set legacy source path");
        let cancel = AtomicBool::new(false);
        for occupied in [false, true] {
            let rust = TestDirectory::new();
            let old = TestDirectory::new();
            for root in [&rust.0, &old.0] {
                fs::write(root.join("stage"), b"ready").unwrap();
                if occupied {
                    fs::write(root.join("target"), b"existing").unwrap();
                }
            }
            let expected = open_existing_file(&rust.0, "stage")
                .unwrap()
                .fingerprint(&cancel)
                .unwrap();
            let result = publish_prepared(&rust.0, "stage", "target", &expected, &cancel);
            let output = Command::new(&python)
                .args([
                    "-I",
                    "-B",
                    "-c",
                    "import sys\nsys.path.insert(0, sys.argv[1])\nfrom GuvenliDosya import publish\ntry:\n publish(sys.argv[2], sys.argv[3])\nexcept FileExistsError:\n print('occupied')\nelse:\n print('published')",
                ])
                .arg(&legacy)
                .arg(old.0.join("stage"))
                .arg(old.0.join("target"))
                .output()
                .unwrap();
            assert!(output.status.success(), "{}", String::from_utf8_lossy(&output.stderr));
            let outcome = if result.is_ok() { "published" } else { "occupied" };
            assert_eq!(String::from_utf8_lossy(&output.stdout).trim(), outcome);
            assert_eq!(result.is_ok(), !occupied);
            assert_eq!(
                fs::read(rust.0.join("target")).unwrap(),
                fs::read(old.0.join("target")).unwrap()
            );
            assert_eq!(rust.0.join("stage").exists(), old.0.join("stage").exists());
        }
    }

    #[cfg(windows)]
    #[test]
    #[ignore = "requires MEDIASIST_TEST_EXISTING_JUNCTION pointing to a real NTFS junction"]
    fn rejects_existing_junction_without_creating_one() {
        let junction = PathBuf::from(
            std::env::var_os("MEDIASIST_TEST_EXISTING_JUNCTION").expect("set junction path"),
        );
        let metadata = fs::symlink_metadata(&junction).unwrap();
        use std::os::windows::fs::MetadataExt;
        assert!(super::is_reparse_point(metadata.file_attributes()));
        let parent = junction.parent().unwrap();
        let member = PathBuf::from(junction.file_name().unwrap()).join("unused.txt");
        let member = member.to_str().unwrap();
        assert!(matches!(
            inspect_existing(parent, member),
            Err(ExistingPathError::Redirect(path)) if path == junction
        ));
        assert!(matches!(
            super::open_existing_file(parent, member),
            Err(ExistingPathError::Redirect(path)) if path == junction
        ));
        assert!(matches!(
            super::open_existing_file(&junction, "unused.txt"),
            Err(ExistingPathError::Redirect(path)) if path == junction
        ));
    }

    #[cfg(windows)]
    #[test]
    #[ignore = "requires a Windows session that allows NTFS junction creation"]
    fn rejects_junction_in_relative_path_or_root() {
        let root = TestDirectory::new();
        let outside = TestDirectory::new();
        fs::write(outside.0.join("file.txt"), b"outside").unwrap();
        let junction = root.0.join("redirect");
        let output = std::process::Command::new("powershell.exe")
            .args([
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "New-Item -ItemType Junction -Path $env:MEDIASIST_LINK -Target $env:MEDIASIST_TARGET -ErrorAction Stop | Out-Null",
            ])
            .env("MEDIASIST_LINK", &junction)
            .env("MEDIASIST_TARGET", &outside.0)
            .output()
            .unwrap();
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );

        let through_root = inspect_existing(&junction, "file.txt");
        let through_relative = inspect_existing(&root.0, "redirect/file.txt");
        let opened = super::open_existing_file(&root.0, "redirect/file.txt");
        fs::remove_dir(&junction).unwrap();
        assert!(matches!(through_root, Err(ExistingPathError::Redirect(path)) if path == junction));
        assert!(matches!(through_relative, Err(ExistingPathError::Redirect(path)) if path == junction));
        assert!(matches!(opened, Err(ExistingPathError::Redirect(path)) if path == junction));
        assert!(outside.0.join("file.txt").is_file());
    }
}
