//! Production Components & Health Check (`Bileşenler`):
//! separates managed component scan (`%LOCALAPPDATA%\MediAsist\components`) from system tool
//! inspection (`Program Files` / `WinGet`), verifies pinned SHA-256 & minimum versions via
//! `CREATE_NO_WINDOW`, and installs user-approved local reviewed ZIP bundles safely.
#![cfg(windows)]
#![cfg_attr(test, allow(dead_code))]

use crate::{
    contracts::{AppError, ErrorCode},
    media::components::{
        ComponentInstallResult, MediaComponentsSummary, check_components, install_local_reviewed_zip,
    },
};
use std::{fs, path::PathBuf};
use tauri::{Runtime, WebviewWindow};

fn managed_components_root() -> PathBuf {
    std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir)
        .join("MediAsist")
        .join("components")
}

fn system_tool_roots() -> Vec<PathBuf> {
    let mut roots = Vec::new();
    for env_key in ["ProgramFiles", "ProgramW6432"] {
        if let Some(pf) = std::env::var_os(env_key).map(PathBuf::from) {
            for sub in [
                pf.join("FFmpeg").join("bin"),
                pf.join("FFmpeg"),
                pf.join("MKVToolNix"),
                pf.join("7-Zip"),
            ] {
                if sub.is_dir() && !roots.contains(&sub) {
                    roots.push(sub);
                }
            }
        }
    }
    if let Some(local) = std::env::var_os("LOCALAPPDATA").map(PathBuf::from) {
        let winget_pkgs = local.join("Microsoft").join("WinGet").join("Packages");
        if let Ok(entries) = fs::read_dir(&winget_pkgs) {
            for entry in entries.flatten() {
                if entry.file_name().to_string_lossy().starts_with("Gyan.FFmpeg")
                    && let Ok(subs) = fs::read_dir(entry.path())
                {
                    for sub in subs.flatten() {
                        let bin = sub.path().join("bin");
                        if bin.is_dir() && !roots.contains(&bin) {
                            roots.push(bin);
                        }
                    }
                }
            }
        }
    }
    roots
}

#[tauri::command]
pub async fn scan_release_components(include_system: bool) -> Result<MediaComponentsSummary, AppError> {
    tauri::async_runtime::spawn_blocking(move || {
        let managed = managed_components_root();
        let extra = if include_system {
            system_tool_roots()
        } else {
            Vec::new()
        };
        Ok(check_components(&managed, &extra))
    })
    .await
    .map_err(|_| AppError {
        code: ErrorCode::Io,
        message: "Bileşen denetimi tamamlanamadı.".into(),
        retryable: true,
    })?
}

#[tauri::command]
pub async fn install_release_component_zip<R: Runtime>(
    window: WebviewWindow<R>,
    group: String,
    approved: bool,
) -> Result<ComponentInstallResult, AppError> {
    if !approved {
        return Err(AppError {
            code: ErrorCode::InvalidInput,
            message: "Bileşen kurulumu için açık kullanıcı onayı gereklidir.".into(),
            retryable: false,
        });
    }
    let zip_path = super::folder_picker::pick_file(window).await?;
    tauri::async_runtime::spawn_blocking(move || {
        let managed = managed_components_root();
        let _ = fs::create_dir_all(&managed);
        install_local_reviewed_zip(&group, &zip_path, approved, &managed).map_err(|err| AppError {
            code: ErrorCode::InvalidInput,
            message: format!("Bileşen ZIP doğrulaması reddedildi: {err:?}"),
            retryable: false,
        })
    })
    .await
    .map_err(|_| AppError {
        code: ErrorCode::Io,
        message: "Bileşen kurulumu yarıda kesildi.".into(),
        retryable: false,
    })?
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn system_component_scan_detects_installed_host_ffmpeg_mkvtoolnix_and_7zip_without_console() {
        let managed = std::env::temp_dir().join("mediasist_empty_managed_test");
        let summary = check_components(&managed, &system_tool_roots());
        assert_eq!(summary.schema_version, 1);
        assert_eq!(summary.groups.len(), 3);
        assert!(
            summary.all_compatible,
            "Expected host FFmpeg 9.0.2, MKVToolNix 103.0, and 7-Zip 26.06 to be compatible: {summary:?}"
        );
    }
}
