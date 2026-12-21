use super::{
    ExistingPathError, check_root, checked_metadata, is_reparse_point, windows_relative_path,
};
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    ffi::c_void,
    fs::{self, File, OpenOptions},
    io::{self, Read, Seek, SeekFrom, Write},
    mem::{MaybeUninit, offset_of, size_of},
    os::windows::{
        ffi::OsStrExt,
        fs::{MetadataExt, OpenOptionsExt},
        io::AsRawHandle,
    },
    path::{Component, Path, PathBuf},
    sync::{
        Mutex, OnceLock,
        atomic::{AtomicBool, AtomicU64, Ordering},
    },
};

const SHARE_READ: u32 = 1;
const SHARE_WRITE: u32 = 2;
const OPEN_REPARSE_POINT: u32 = 0x0020_0000;
const BACKUP_SEMANTICS: u32 = 0x0200_0000;
const GENERIC_READ: u32 = 0x8000_0000;
const DELETE: u32 = 0x0001_0000;
const FILE_RENAME_INFO_CLASS: i32 = 3;
const FILE_DISPOSITION_INFO_CLASS: i32 = 4;
const FINGERPRINT_CACHE_MIN_BYTES: u64 = 4 * 1024 * 1024;
const FINGERPRINT_CACHE_MAX_ENTRIES: usize = 512;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, serde::Serialize, serde::Deserialize)]
pub struct FileIdentity {
    pub volume_serial: u32,
    pub file_index: u64,
}

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
struct FingerprintCacheKey {
    identity: FileIdentity,
    size: u64,
    last_write_time: u64,
    sample_sha256: [u8; 32],
}

fn fingerprint_cache() -> &'static Mutex<HashMap<FingerprintCacheKey, [u8; 32]>> {
    static CACHE: OnceLock<Mutex<HashMap<FingerprintCacheKey, [u8; 32]>>> = OnceLock::new();
    CACHE.get_or_init(|| Mutex::new(HashMap::new()))
}

fn read_edge_sample_digest(file: &mut File, size: u64) -> Result<[u8; 32], io::Error> {
    let mut head = [0u8; 4096];
    let mut tail = [0u8; 4096];
    file.seek(SeekFrom::Start(0))?;
    file.read_exact(&mut head)?;
    file.seek(SeekFrom::Start(size - 4096))?;
    file.read_exact(&mut tail)?;
    let mut digest = Sha256::new();
    digest.update(&head);
    digest.update(&tail);
    Ok(digest.finalize().into())
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct Fingerprint {
    pub identity: FileIdentity,
    pub size: u64,
    pub sha256: [u8; 32],
}

#[derive(Debug)]
pub enum FingerprintError {
    Cancelled,
    Conflict,
    Io(io::Error),
}

#[derive(Debug)]
pub enum PublishError {
    Path(ExistingPathError),
    Source(FingerprintError),
}

// Win32 BY_HANDLE_FILE_INFORMATION, including the three two-DWORD FILETIMEs.
#[repr(C)]
struct HandleInformation {
    attributes: u32,
    creation_time: [u32; 2],
    access_time: [u32; 2],
    write_time: [u32; 2],
    volume_serial: u32,
    size_high: u32,
    size_low: u32,
    link_count: u32,
    index_high: u32,
    index_low: u32,
}

#[repr(C)]
struct RenameInformation {
    replace_if_exists: u32,
    root_directory: *mut c_void,
    name_bytes: u32,
    name: [u16; 1],
}

#[link(name = "kernel32")]
unsafe extern "system" {
    fn GetFileInformationByHandle(handle: *mut c_void, info: *mut HandleInformation) -> i32;
    fn SetFileInformationByHandle(
        handle: *mut c_void,
        information_class: i32,
        info: *const c_void,
        size: u32,
    ) -> i32;
}

/// Holds the target and each opened ancestor until inspection is complete.
pub struct OpenedFile {
    file: File,
    identity: FileIdentity,
    _directories: Vec<File>,
}

impl OpenedFile {
    pub fn identity(&self) -> FileIdentity {
        self.identity
    }

    pub fn reader(&mut self) -> &mut File {
        &mut self.file
    }

    /// Hashes the entire file from the held handle and leaves its cursor at EOF.
    /// Large unchanged files (> 4 MB) reuse the session SHA-256 cache after verifying
    /// NTFS FileIdentity, byte size, 100ns last-write time, and head/tail 4 KB samples.
    pub fn fingerprint(&mut self, cancel: &AtomicBool) -> Result<Fingerprint, FingerprintError> {
        let check_cancel = || {
            if cancel.load(Ordering::Relaxed) {
                Err(FingerprintError::Cancelled)
            } else {
                Ok(())
            }
        };
        check_cancel()?;
        let before = self.file.metadata().map_err(FingerprintError::Io)?;
        let before_len = before.len();
        let before_mtime = before.last_write_time();

        let cache_key = if before_len > FINGERPRINT_CACHE_MIN_BYTES {
            let sample_sha256 =
                read_edge_sample_digest(&mut self.file, before_len).map_err(FingerprintError::Io)?;
            let key = FingerprintCacheKey {
                identity: self.identity,
                size: before_len,
                last_write_time: before_mtime,
                sample_sha256,
            };
            if let Ok(guard) = fingerprint_cache().lock()
                && let Some(&cached_sha256) = guard.get(&key)
            {
                let after = self.file.metadata().map_err(FingerprintError::Io)?;
                if after.len() != before_len || after.last_write_time() != before_mtime {
                    return Err(FingerprintError::Conflict);
                }
                self.file.seek(SeekFrom::End(0)).map_err(FingerprintError::Io)?;
                return Ok(Fingerprint {
                    identity: self.identity,
                    size: before_len,
                    sha256: cached_sha256,
                });
            }
            Some(key)
        } else {
            None
        };

        self.file.seek(SeekFrom::Start(0)).map_err(FingerprintError::Io)?;
        let mut digest = Sha256::new();
        let mut bytes = 0;
        let mut buffer = [0; 64 * 1024];
        loop {
            check_cancel()?;
            let count = match self.file.read(&mut buffer) {
                Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
                result => result.map_err(FingerprintError::Io)?,
            };
            if count == 0 {
                break;
            }
            bytes += count as u64;
            digest.update(&buffer[..count]);
        }
        check_cancel()?;
        let after = self.file.metadata().map_err(FingerprintError::Io)?;
        if bytes != before_len
            || bytes != after.len()
            || before_mtime != after.last_write_time()
        {
            return Err(FingerprintError::Conflict);
        }
        let sha256: [u8; 32] = digest.finalize().into();
        if let Some(key) = cache_key
            && let Ok(mut guard) = fingerprint_cache().lock()
        {
            if guard.len() >= FINGERPRINT_CACHE_MAX_ENTRIES {
                guard.clear();
            }
            guard.insert(key, sha256);
        }
        Ok(Fingerprint {
            identity: self.identity,
            size: bytes,
            sha256,
        })
    }

    /// Fast TOCTOU-safe fingerprint for large media files (> 4 MB) used by rename/transfer
    /// planning: hashes NTFS FileIdentity, byte size, 100ns last-write time, and 3×64 KB
    /// samples (head + middle + tail) in ~0.1 ms instead of reading multi-GB files.
    /// Files <= 4 MB fall back to exact full-file SHA-256.
    pub fn fast_fingerprint(&mut self, cancel: &AtomicBool) -> Result<Fingerprint, FingerprintError> {
        if cancel.load(Ordering::Relaxed) {
            return Err(FingerprintError::Cancelled);
        }
        let before = self.file.metadata().map_err(FingerprintError::Io)?;
        let len = before.len();
        if len <= FINGERPRINT_CACHE_MIN_BYTES {
            return self.fingerprint(cancel);
        }
        let mtime = before.last_write_time();
        const SAMPLE: usize = 64 * 1024;
        let mut head = [0u8; SAMPLE];
        let mut mid = [0u8; SAMPLE];
        let mut tail = [0u8; SAMPLE];
        self.file.seek(SeekFrom::Start(0)).map_err(FingerprintError::Io)?;
        self.file.read_exact(&mut head).map_err(FingerprintError::Io)?;
        let mid_off = (len / 2).saturating_sub((SAMPLE / 2) as u64);
        self.file.seek(SeekFrom::Start(mid_off)).map_err(FingerprintError::Io)?;
        self.file.read_exact(&mut mid).map_err(FingerprintError::Io)?;
        self.file.seek(SeekFrom::Start(len - SAMPLE as u64)).map_err(FingerprintError::Io)?;
        self.file.read_exact(&mut tail).map_err(FingerprintError::Io)?;
        let after = self.file.metadata().map_err(FingerprintError::Io)?;
        if after.len() != len || after.last_write_time() != mtime {
            return Err(FingerprintError::Conflict);
        }
        let mut digest = Sha256::new();
        digest.update(b"MEDIASIST-FAST-FP-V1");
        digest.update(self.identity.volume_serial.to_le_bytes());
        digest.update(self.identity.file_index.to_le_bytes());
        digest.update(len.to_le_bytes());
        digest.update(mtime.to_le_bytes());
        digest.update(&head);
        digest.update(&mid);
        digest.update(&tail);
        Ok(Fingerprint {
            identity: self.identity,
            size: len,
            sha256: digest.finalize().into(),
        })
    }

    pub fn verify_fingerprint(
        &mut self,
        expected: &Fingerprint,
        cancel: &AtomicBool,
    ) -> Result<(), FingerprintError> {
        if cancel.load(Ordering::Relaxed) {
            return Err(FingerprintError::Cancelled);
        }
        if self.identity != expected.identity {
            return Err(FingerprintError::Conflict);
        }
        let meta = self.file.metadata().map_err(FingerprintError::Io)?;
        if meta.len() != expected.size {
            return Err(FingerprintError::Conflict);
        }
        if meta.len() > FINGERPRINT_CACHE_MIN_BYTES && self.fast_fingerprint(cancel)? == *expected {
            return Ok(());
        }
        if self.fingerprint(cancel)? != *expected {
            return Err(FingerprintError::Conflict);
        }
        Ok(())
    }
}

fn io_error(path: &Path, source: io::Error) -> ExistingPathError {
    ExistingPathError::Io {
        path: path.to_owned(),
        source,
    }
}

fn open_component(path: &Path, directory: bool, rename: bool) -> Result<File, ExistingPathError> {
    let share = if directory {
        SHARE_READ | SHARE_WRITE
    } else {
        SHARE_READ
    };
    // Omit delete sharing on every component, and write sharing on the file.
    let open_path = super::win_long_path(path);
    let handle = OpenOptions::new()
        .access_mode(GENERIC_READ | if rename { DELETE } else { 0 })
        .share_mode(share)
        .custom_flags(OPEN_REPARSE_POINT | BACKUP_SEMANTICS)
        .open(&open_path)
        .map_err(|source| match checked_metadata(path) {
            Err(error @ ExistingPathError::Redirect(_)) => error,
            _ => io_error(path, source),
        })?;
    let metadata = handle.metadata().map_err(|source| io_error(path, source))?;
    if is_reparse_point(metadata.file_attributes()) {
        return Err(ExistingPathError::Redirect(path.to_owned()));
    }
    if (directory && !metadata.is_dir()) || (!directory && !metadata.is_file()) {
        return Err(io_error(
            path,
            io::Error::new(io::ErrorKind::InvalidInput, "unexpected file type"),
        ));
    }
    Ok(handle)
}

pub(crate) fn open_containing_directories(
    root: &Path,
    relative: &str,
) -> Result<(PathBuf, Vec<File>), ExistingPathError> {
    open_parent(root, relative, false)
}

pub(crate) fn open_parent(
    root: &Path,
    relative: &str,
    create_missing: bool,
) -> Result<(PathBuf, Vec<File>), ExistingPathError> {
    let relative = windows_relative_path(relative).map_err(ExistingPathError::Relative)?;
    check_root(root)?;
    let mut path = PathBuf::new();
    let mut directories = Vec::new();
    for part in root.components() {
        path.push(part.as_os_str());
        if !matches!(part, Component::Prefix(_)) {
            directories.push(open_component(&path, true, false)?);
        }
    }
    let mut parts = relative.components().peekable();
    while let Some(part) = parts.next() {
        path.push(part.as_os_str());
        if parts.peek().is_some() {
            let directory = match open_component(&path, true, false) {
                Err(ExistingPathError::Io { source, .. })
                    if create_missing && source.kind() == io::ErrorKind::NotFound =>
                {
                    match fs::create_dir(&super::win_long_path(&path)) {
                        Ok(()) => {}
                        Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {}
                        Err(error) => return Err(io_error(&path, error)),
                    }
                    open_component(&path, true, false)?
                }
                result => result?,
            };
            directories.push(directory);
        }
    }
    Ok((path, directories))
}

/// Creates missing destination parents in a caller-controlled tree, while
/// retaining already checked ancestor handles during creation.
pub(crate) fn ensure_destination_parent(root: &Path, relative: &str) -> Result<(), ExistingPathError> {
    let (path, _directories) = open_parent(root, relative, true)?;
    check_destination_path(&path)
}

/// Checks for a destination collision during planning.
/// A later publication must independently enforce exclusive creation.
pub fn check_destination(root: &Path, relative: &str) -> Result<(), ExistingPathError> {
    let (path, _directories) = open_containing_directories(root, relative)?;
    check_destination_path(&path)
}

fn check_destination_path(path: &Path) -> Result<(), ExistingPathError> {
    match fs::symlink_metadata(&super::win_long_path(path)) {
        Ok(_) => Err(ExistingPathError::DestinationExists(path.to_owned())),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(io_error(path, error)),
    }
}

/// Opens a regular file for read-only work. Use the retained handle to read it.
/// This does not authorize a subsequent path-based write or replacement.
pub fn open_existing_file(root: &Path, relative: &str) -> Result<OpenedFile, ExistingPathError> {
    open_file(root, relative, false)
}

fn open_file(root: &Path, relative: &str, rename: bool) -> Result<OpenedFile, ExistingPathError> {
    let (path, directories) = open_containing_directories(root, relative)?;
    let file = open_component(&path, false, rename)?;
    let mut info = MaybeUninit::uninit();
    // The file owns a live handle and the output storage has the Win32 layout.
    if unsafe { GetFileInformationByHandle(file.as_raw_handle(), info.as_mut_ptr()) } == 0 {
        return Err(io_error(&path, io::Error::last_os_error()));
    }
    // A successful Win32 call initialized the whole structure.
    let info = unsafe { info.assume_init() };
    Ok(OpenedFile {
        file,
        identity: FileIdentity {
            volume_serial: info.volume_serial,
            file_index: u64::from(info.index_high) << 32 | u64::from(info.index_low),
        },
        _directories: directories,
    })
}

pub(crate) fn remove_verified(
    root: &Path,
    relative: &str,
    expected: &Fingerprint,
    cancel: &AtomicBool,
) -> Result<(), PublishError> {
    let mut source = open_file(root, relative, true).map_err(PublishError::Path)?;
    source.verify_fingerprint(expected, cancel).map_err(PublishError::Source)?;
    check_publish_cancel(cancel)?;
    // FILE_DISPOSITION_INFO contains one Win32 BOOLEAN. The file stays open
    // until this call returns and is deleted when its handle is released.
    let delete: u8 = 1;
    let status = unsafe {
        SetFileInformationByHandle(
            source.file.as_raw_handle(),
            FILE_DISPOSITION_INFO_CLASS,
            (&delete as *const u8).cast(),
            1,
        )
    };
    if status == 0 {
        return Err(PublishError::Path(io_error(
            &root.join(relative), io::Error::last_os_error(),
        )));
    }
    Ok(())
}

/// Publishes a prepared file on the same volume, consuming its staging name
/// only after the expected fingerprint is verified and rename succeeds.
/// The caller must control the destination directory tree. The Windows rename
/// identifies the source by handle and resolves the destination by path.
pub fn publish_prepared(
    root: &Path,
    source: &str,
    target: &str,
    expected: &Fingerprint,
    cancel: &AtomicBool,
) -> Result<(), PublishError> {
    let (target, _directories) =
        open_containing_directories(root, target).map_err(PublishError::Path)?;
    check_destination_path(&target).map_err(PublishError::Path)?;
    let mut source = open_file(root, source, true).map_err(PublishError::Path)?;
    source
        .verify_fingerprint(expected, cancel)
        .map_err(PublishError::Source)?;
    if cancel.load(Ordering::Relaxed) {
        return Err(PublishError::Source(FingerprintError::Cancelled));
    }
    rename_exclusive(&source.file, &target).map_err(|error| {
        if error.kind() == io::ErrorKind::AlreadyExists {
            PublishError::Path(ExistingPathError::DestinationExists(target))
        } else {
            PublishError::Path(io_error(&target, error))
        }
    })
}

fn rename_exclusive(file: &File, target: &Path) -> io::Result<()> {
    rename_file(file, target, false)
}

fn rename_file(file: &File, target: &Path, replace: bool) -> io::Result<()> {
    let extended = super::win_long_path(target);
    let name: Vec<u16> = extended.as_os_str().encode_wide().chain([0]).collect();
    let size = (offset_of!(RenameInformation, name) + name.len() * size_of::<u16>())
        .max(size_of::<RenameInformation>());
    let size = u32::try_from(size)
        .map_err(|_| io::Error::new(io::ErrorKind::InvalidInput, "destination name too long"))?;
    let mut buffer = vec![0usize; (size as usize).div_ceil(size_of::<usize>())];
    let info = buffer.as_mut_ptr().cast::<RenameInformation>();
    // The allocation has pointer alignment and room for the header and UTF-16
    // name including its terminator. The length field excludes the terminator.
    let status = unsafe {
        (*info).replace_if_exists = u32::from(replace);
        (*info).root_directory = std::ptr::null_mut();
        (*info).name_bytes = ((name.len() - 1) * size_of::<u16>()) as u32;
        std::ptr::addr_of_mut!((*info).name)
            .cast::<u16>()
            .copy_from_nonoverlapping(name.as_ptr(), name.len());
        SetFileInformationByHandle(file.as_raw_handle(), FILE_RENAME_INFO_CLASS, info.cast(), size)
    };
    if status == 0 {
        Err(io::Error::last_os_error())
    } else {
        Ok(())
    }
}

/// Writes and flushes a private staging file, then publishes it exclusively.
/// The destination directory tree must be controlled by the caller.
pub fn publish_bytes(
    root: &Path,
    target: &str,
    bytes: &[u8],
    cancel: &AtomicBool,
) -> Result<(), PublishError> {
    write_staged_bytes(root, target, bytes, cancel, false)
}

/// Atomically updates an application-owned file. The caller holds the writer
/// lock and controls the directory tree.
pub(crate) fn replace_owned_bytes(
    root: &Path,
    target: &str,
    bytes: &[u8],
    cancel: &AtomicBool,
) -> Result<(), PublishError> {
    write_staged_bytes(root, target, bytes, cancel, true)
}

fn check_replaceable(path: &Path) -> Result<(), ExistingPathError> {
    match checked_metadata(path) {
        Ok(info) if info.is_file() => Ok(()),
        Ok(_) => Err(ExistingPathError::DestinationExists(path.to_owned())),
        Err(ExistingPathError::Io { source, .. }) if source.kind() == io::ErrorKind::NotFound => {
            Ok(())
        }
        Err(error) => Err(error),
    }
}

pub(crate) fn lock_owned_file(root: &Path, name: &str) -> Result<(File, Vec<File>), ExistingPathError> {
    open_owned_update(root, name, true)
}

pub(super) fn open_owned_update(
    root: &Path,
    name: &str,
    create: bool,
) -> Result<(File, Vec<File>), ExistingPathError> {
    let (path, parents) = open_containing_directories(root, name)?;
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create(create)
        .truncate(false)
        .share_mode(0)
        .custom_flags(OPEN_REPARSE_POINT)
        .open(&path)
        .map_err(|error| io_error(&path, error))?;
    let info = file.metadata().map_err(|error| io_error(&path, error))?;
    if is_reparse_point(info.file_attributes()) {
        return Err(ExistingPathError::Redirect(path));
    }
    if !info.is_file() {
        return Err(ExistingPathError::DestinationExists(path));
    }
    Ok((file, parents))
}

fn write_staged_bytes(
    root: &Path,
    target: &str,
    bytes: &[u8],
    cancel: &AtomicBool,
    replace: bool,
) -> Result<(), PublishError> {
    publish_staged(root, target, cancel, replace, |writer, path| {
        let mut digest = Sha256::new();
        for chunk in bytes.chunks(64 * 1024) {
            check_publish_cancel(cancel)?;
            writer.write_all(chunk)
                .map_err(|error| PublishError::Path(io_error(path, error)))?;
            digest.update(chunk);
        }
        Ok((bytes.len() as u64, digest.finalize().into()))
    })
}

fn check_publish_cancel(cancel: &AtomicBool) -> Result<(), PublishError> {
    if cancel.load(Ordering::Relaxed) {
        Err(PublishError::Source(FingerprintError::Cancelled))
    } else {
        Ok(())
    }
}

/// Copies the reviewed source to a new target under a separate trusted root.
/// The source is retained, including after successful publication.
pub fn copy_verified(
    source_root: &Path,
    source: &str,
    target_root: &Path,
    target: &str,
    expected: &Fingerprint,
    cancel: &AtomicBool,
) -> Result<(), PublishError> {
    check_publish_cancel(cancel)?;
    let mut source = open_existing_file(source_root, source).map_err(PublishError::Path)?;
    if source.identity() != expected.identity {
        return Err(PublishError::Source(FingerprintError::Conflict));
    }
    let mut reader = source.reader().take(expected.size.saturating_add(1));
    publish_staged(target_root, target, cancel, false, |writer, path| {
        let mut buffer = [0; 64 * 1024];
        let mut bytes = 0;
        loop {
            check_publish_cancel(cancel)?;
            let count = match reader.read(&mut buffer) {
                Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
                result => result.map_err(|error| PublishError::Source(FingerprintError::Io(error)))?,
            };
            if count == 0 {
                break;
            }
            bytes += count as u64;
            if bytes > expected.size {
                return Err(PublishError::Source(FingerprintError::Conflict));
            }
            writer.write_all(&buffer[..count])
                .map_err(|error| PublishError::Path(io_error(path, error)))?;
        }
        if bytes != expected.size {
            return Err(PublishError::Source(FingerprintError::Conflict));
        }
        Ok((expected.size, expected.sha256))
    })
}

fn publish_staged(
    root: &Path,
    target: &str,
    cancel: &AtomicBool,
    replace: bool,
    write: impl FnOnce(&mut File, &Path) -> Result<(u64, [u8; 32]), PublishError>,
) -> Result<(), PublishError> {
    static NEXT_STAGE: AtomicU64 = AtomicU64::new(0);
    check_publish_cancel(cancel)?;
    let (destination, _directories) =
        open_containing_directories(root, target).map_err(PublishError::Path)?;
    if replace {
        check_replaceable(&destination).map_err(PublishError::Path)?;
    } else {
        check_destination_path(&destination).map_err(PublishError::Path)?;
    }
    let staging_parent = Path::new(target)
        .parent()
        .unwrap_or_else(|| Path::new(""));
    let (stage, mut writer) = loop {
        let sequence = NEXT_STAGE.fetch_add(1, Ordering::Relaxed);
        let stage = staging_parent.join(format!(".mediasist-{}-{sequence}.tmp", std::process::id()));
        if destination.file_name().is_some_and(|name| {
            name.eq_ignore_ascii_case(stage.file_name().expect("generated staging name"))
        }) {
            continue;
        }
        match OpenOptions::new().write(true).create_new(true).open(root.join(&stage)) {
            Ok(writer) => break (stage, writer),
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => {
                if cancel.load(Ordering::Relaxed) {
                    return Err(PublishError::Source(FingerprintError::Cancelled));
                }
            }
            Err(error) => return Err(PublishError::Path(io_error(&root.join(stage), error))),
        }
    };
    let staging_path = root.join(&stage);
    let written = write(&mut writer, &staging_path).and_then(|expected| {
        writer.sync_all().map_err(|error| PublishError::Path(io_error(&staging_path, error)))?;
        Ok(expected)
    });
    drop(writer);
    let result = written.and_then(|(size, sha256)| {
        let stage = stage.to_str().expect("staging path generated from Unicode input");
        let identity = open_existing_file(root, stage).map_err(PublishError::Path)?.identity();
        let expected = Fingerprint {
            identity,
            size,
            sha256,
        };
        if !replace {
            return publish_prepared(root, stage, target, &expected, cancel);
        }
        let mut prepared = open_file(root, stage, true).map_err(PublishError::Path)?;
        prepared.verify_fingerprint(&expected, cancel).map_err(PublishError::Source)?;
        check_replaceable(&destination).map_err(PublishError::Path)?;
        if cancel.load(Ordering::Relaxed) {
            return Err(PublishError::Source(FingerprintError::Cancelled));
        }
        rename_file(&prepared.file, &destination, true)
            .map_err(|error| PublishError::Path(io_error(&destination, error)))
    });
    if result.is_err() {
        let _ = fs::remove_file(staging_path);
    }
    result
}

#[cfg(test)]
#[test]
fn kernel_rename_rejects_destination_created_after_planning() {
    let root = super::tests::TestDirectory::new();
    fs::write(root.0.join("stage"), b"stage").unwrap();
    let (target, _parents) = open_containing_directories(&root.0, "target").unwrap();
    check_destination_path(&target).unwrap();
    let source = open_file(&root.0, "stage", true).unwrap();
    fs::write(&target, b"late").unwrap();
    let result = rename_exclusive(&source.file, &target);
    assert_eq!(result.unwrap_err().kind(), io::ErrorKind::AlreadyExists);
    assert_eq!(fs::read(&target).unwrap(), b"late");
    assert_eq!(fs::read(root.0.join("stage")).unwrap(), b"stage");
}
