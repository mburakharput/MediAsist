use super::{
    MediaTool, ToolProcessError,
    inspection::{InspectionError, inspect_mkvmerge},
    process,
    remux::sha256_file,
    tracks::track_signature,
};
use crate::file_safety::{ExistingPathError, Fingerprint, open_existing_file};
use std::{
    fs::{self, OpenOptions},
    io::{Read, Write},
    path::Path,
    process::Command,
    sync::atomic::AtomicBool,
    time::Duration,
};

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TitleSyncResult {
    pub target: String,
    pub title: String,
    pub backup: String,
    #[serde(default)]
    pub unchanged: bool,
    #[serde(skip)]
    pub(crate) fingerprint: Option<Fingerprint>,
}

#[derive(Debug)]
pub enum MetadataError {
    Inspection(InspectionError),
    Process(ToolProcessError),
    Path(ExistingPathError),
    Io(std::io::Error),
    NotMkv,
    ToolNotFound,
    SourceChanged,
    VerificationFailed(String),
}

fn generate_token() -> String {
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    format!("{now:012x}")
}

fn copy_and_fsync_exclusive(src: &Path, dst: &Path) -> Result<(), std::io::Error> {
    let mut reader = fs::File::open(src)?;
    let mut writer = OpenOptions::new().write(true).create_new(true).open(dst)?;
    let mut buf = vec![0u8; 4 * 1024 * 1024];
    loop {
        let n = reader.read(&mut buf)?;
        if n == 0 {
            break;
        }
        writer.write_all(&buf[..n])?;
    }
    writer.flush()?;
    writer.sync_all()
}

pub fn sync_internal_title(
    tool_dir: &Path,
    root: &Path,
    relative: &str,
    cancel: &AtomicBool,
) -> Result<TitleSyncResult, MetadataError> {
    sync_internal_title_with_backup(tool_dir, root, relative, true, cancel)
}

pub fn sync_internal_title_with_backup(
    tool_dir: &Path,
    root: &Path,
    relative: &str,
    keep_backup: bool,
    cancel: &AtomicBool,
) -> Result<TitleSyncResult, MetadataError> {
    let path_rel = Path::new(relative);
    if !path_rel
        .extension()
        .is_some_and(|e| e.eq_ignore_ascii_case("mkv"))
    {
        return Err(MetadataError::NotMkv);
    }

    let executable = MediaTool::Mkvpropedit.layout().1;
    let _propedit_lease =
        open_existing_file(tool_dir, executable).map_err(|_| MetadataError::ToolNotFound)?;
    let source_lease = open_existing_file(root, relative).map_err(MetadataError::Path)?;

    let source_full = root.join(relative);
    let stem = path_rel.file_stem().and_then(|s| s.to_str()).unwrap_or("");
    let file_name = path_rel.file_name().and_then(|s| s.to_str()).unwrap_or("");
    let parent = path_rel.parent().unwrap_or_else(|| Path::new(""));

    // Skip immediately if the MKV container title already matches the target filename stem.
    let initial_report = inspect_mkvmerge(tool_dir, root, relative, cancel).ok();
    let existing_title = initial_report.as_ref().and_then(|report| {
        report
            .raw
            .get("container")
            .and_then(|c| c.get("properties"))
            .and_then(|p| p.get("title"))
            .and_then(|v| v.as_str())
    });
    if existing_title.map(str::trim) == Some(stem) {
        return Ok(TitleSyncResult {
            target: relative.replace('\\', "/"),
            title: stem.to_owned(),
            backup: String::new(),
            unchanged: true,
            fingerprint: None,
        });
    }

    // Fast in-place path when user disabled `.backup` retention: `mkvpropedit` edits
    // the EBML Info header in ~15 ms without copying or re-hashing multi-GB video streams.
    if !keep_backup {
        drop(source_lease);
        let mut command = Command::new(tool_dir.join(executable));
        command.current_dir(tool_dir).env_clear();
        if let Some(system_root) = std::env::var_os("SystemRoot") {
            command.env("SystemRoot", system_root);
        }
        command
            .arg(&source_full)
            .arg("--edit")
            .arg("info")
            .arg("--set")
            .arg(format!("title={stem}"));
        process::run(command, Duration::from_secs(60), 4 * 1024 * 1024, cancel)
            .map_err(MetadataError::Process)?;
        let fingerprint = open_existing_file(root, relative)
            .ok()
            .and_then(|mut lease| lease.fingerprint(cancel).ok());
        return Ok(TitleSyncResult {
            target: relative.replace('\\', "/"),
            title: stem.to_owned(),
            backup: String::new(),
            unchanged: false,
            fingerprint,
        });
    }

    let token = generate_token();
    let token_short = if token.len() >= 12 { &token[..12] } else { &token };

    let temp_name = format!(".{stem}.{token_short}.temp.mkv");
    let temp_rel = parent.join(&temp_name);
    let temp_full = root.join(&temp_rel);

    let backup_name = format!(".{file_name}.{token_short}.backup");
    let backup_rel = parent.join(&backup_name);
    let backup_full = root.join(&backup_rel);

    let initial_hash = sha256_file(&source_full).map_err(MetadataError::Io)?;
    let initial_report = match initial_report {
        Some(report) => report,
        None => inspect_mkvmerge(tool_dir, root, relative, cancel).map_err(MetadataError::Inspection)?,
    };

    copy_and_fsync_exclusive(&source_full, &temp_full).map_err(MetadataError::Io)?;

    let temp_str = temp_rel.to_string_lossy().into_owned();
    let result = (|| -> Result<TitleSyncResult, MetadataError> {
        if sha256_file(&temp_full).map_err(MetadataError::Io)? != initial_hash {
            return Err(MetadataError::VerificationFailed(
                "Başlık çalışma kopyası doğrulanamadı.".into(),
            ));
        }

        let mut command = Command::new(tool_dir.join(executable));
        command.current_dir(tool_dir).env_clear();
        if let Some(system_root) = std::env::var_os("SystemRoot") {
            command.env("SystemRoot", system_root);
        }
        command
            .arg(&temp_full)
            .arg("--edit")
            .arg("info")
            .arg("--set")
            .arg(format!("title={stem}"));

        process::run(command, Duration::from_secs(60), 4 * 1024 * 1024, cancel)
            .map_err(MetadataError::Process)?;

        let updated_report = inspect_mkvmerge(tool_dir, root, &temp_str, cancel)
            .map_err(MetadataError::Inspection)?;

        let updated_title = updated_report
            .raw
            .get("container")
            .and_then(|c| c.get("properties"))
            .and_then(|p| p.get("title"))
            .and_then(|v| v.as_str());

        if updated_title != Some(stem) {
            return Err(MetadataError::VerificationFailed(
                "Yeni iç başlık doğrulanamadı.".into(),
            ));
        }

        if track_signature(&updated_report.raw) != track_signature(&initial_report.raw) {
            return Err(MetadataError::VerificationFailed(
                "Parça yapısı değişti; kaynak korundu.".into(),
            ));
        }

        let f = OpenOptions::new()
            .read(true)
            .write(true)
            .open(&temp_full)
            .map_err(MetadataError::Io)?;
        f.sync_all().map_err(MetadataError::Io)?;
        drop(f);
        let fingerprint = open_existing_file(root, &temp_str).map_err(MetadataError::Path)?
            .fingerprint(cancel).map_err(|cause| MetadataError::VerificationFailed(format!("{cause:?}")))?;

        if sha256_file(&source_full).map_err(MetadataError::Io)? != initial_hash {
            return Err(MetadataError::SourceChanged);
        }

        drop(source_lease);

        fs::rename(&source_full, &backup_full).map_err(MetadataError::Io)?;
        if let Err(e) = fs::rename(&temp_full, &source_full) {
            let _ = fs::rename(&backup_full, &source_full);
            return Err(MetadataError::Io(e));
        }

        let backup = if keep_backup {
            backup_rel.to_string_lossy().replace('\\', "/")
        } else {
            let _ = fs::remove_file(&backup_full);
            String::new()
        };

        Ok(TitleSyncResult {
            target: relative.replace('\\', "/"),
            title: stem.to_owned(),
            backup,
            unchanged: false,
            fingerprint: Some(fingerprint),
        })
    })();

    let _ = fs::remove_file(&temp_full);

    result
}
