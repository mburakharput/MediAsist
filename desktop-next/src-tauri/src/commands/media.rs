#![cfg_attr(test, allow(dead_code))]

use crate::{
    contracts::{AppError, ErrorCode},
    media::{
        MediaReport, MediaTool, SubtitlePlan, ToolDiscovery,
        components::{
            ComponentInstallResult, MediaComponentsSummary, check_components,
            install_local_reviewed_zip,
        },
        export::{ExportResult, MergeSelection, clip_video, extract_track, merge_tracks},
        inspection::{inspect_ffprobe, inspect_mkvmerge},
        metadata::{TitleSyncResult, sync_internal_title},
        remux::{RemuxPlan, RemuxResult, remux_mkv},
        tracks::plan_subtitles,
    },
};
use std::{
    fs,
    path::PathBuf,
    sync::atomic::AtomicBool,
};
use tauri::State;

pub struct DevelopmentMedia {
    pub media_root: Option<PathBuf>,
    pub tools_root: Option<PathBuf>,
    pub extra_tool_roots: Vec<PathBuf>,
}

impl DevelopmentMedia {
    pub fn from_environment() -> Self {
        let media_root = std::env::var_os("MEDIASIST_DEV_MEDIA_ROOT")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute());
        let tools_root = std::env::var_os("MEDIASIST_DEV_TOOLS_ROOT")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute());

        let mut extra_roots = Vec::new();
        for loc in [
            r"C:\Program Files\MKVToolNix",
            r"C:\Program Files (x86)\MKVToolNix",
            r"C:\Program Files\7-Zip",
            r"C:\Program Files (x86)\7-Zip",
        ] {
            let p = PathBuf::from(loc);
            if p.is_dir() {
                extra_roots.push(p);
            }
        }
        if let Some(user_profile) = std::env::var_os("USERPROFILE") {
            let pkgs = PathBuf::from(&user_profile)
                .join(r"AppData\Local\Microsoft\WinGet\Packages");
            if let Ok(entries) = fs::read_dir(&pkgs) {
                for entry in entries.flatten() {
                    let name = entry.file_name();
                    if name.to_string_lossy().starts_with("Gyan.FFmpeg_")
                        && let Ok(subs) = fs::read_dir(entry.path())
                    {
                        for sub in subs.flatten() {
                            let bin = sub.path().join("bin");
                            if bin.is_dir() {
                                extra_roots.push(bin);
                            }
                        }
                    }
                }
            }
            let winget = PathBuf::from(user_profile).join(r"AppData\Local\Microsoft\WinGet\Links");
            if winget.is_dir() {
                extra_roots.push(winget);
            }
        }

        Self {
            media_root,
            tools_root,
            extra_tool_roots: extra_roots,
        }
    }

    pub fn find_tool_folder(&self, tool: MediaTool) -> Option<PathBuf> {
        let bundled_dummy = PathBuf::from("C:\\dummy_bundled");
        let bundled = self.tools_root.as_deref().unwrap_or(&bundled_dummy);

        let discovery = ToolDiscovery {
            bundled_root: bundled,
            development_roots: &self.extra_tool_roots,
            bundled_only: false,
        };

        discovery
            .find(tool)
            .and_then(|loc| loc.path.parent().map(|p| p.to_path_buf()))
    }
}

fn err_invalid(msg: &str) -> AppError {
    AppError {
        code: ErrorCode::InvalidInput,
        message: msg.to_owned(),
        retryable: false,
    }
}

fn err_io(msg: &str) -> AppError {
    AppError {
        code: ErrorCode::Io,
        message: msg.to_owned(),
        retryable: false,
    }
}

#[tauri::command]
pub async fn inspect_development_media(
    relative: String,
    tool: Option<String>,
    state: State<'_, DevelopmentMedia>,
) -> Result<MediaReport, AppError> {
    let root = state
        .media_root
        .clone()
        .ok_or_else(|| err_invalid("Medya klasörü yapılandırılmadı."))?;
    let target_tool = match tool.as_deref() {
        Some("ffprobe") => MediaTool::Ffprobe,
        _ => MediaTool::Mkvmerge,
    };
    let tool_folder = state
        .find_tool_folder(target_tool)
        .ok_or_else(|| err_invalid("Gerekli medya inceleme aracı bulunamadı."))?;

    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        if target_tool == MediaTool::Ffprobe {
            inspect_ffprobe(&tool_folder, &root, &relative, &cancel)
                .map_err(|e| err_io(&format!("FFprobe inceleme hatası: {e:?}")))
        } else {
            inspect_mkvmerge(&tool_folder, &root, &relative, &cancel)
                .map_err(|e| err_io(&format!("MKVToolNix inceleme hatası: {e:?}")))
        }
    })
    .await
    .map_err(|_| err_io("İşlem zaman aşımına uğradı veya durduruldu."))?
}

#[tauri::command]
pub async fn plan_development_tracks(
    relative: String,
    state: State<'_, DevelopmentMedia>,
) -> Result<SubtitlePlan, AppError> {
    let report = inspect_development_media(relative, Some("mkvmerge".into()), state).await?;
    Ok(plan_subtitles(&report))
}

#[tauri::command]
pub async fn apply_development_remux(
    relative: String,
    plan: RemuxPlan,
    state: State<'_, DevelopmentMedia>,
) -> Result<RemuxResult, AppError> {
    let root = state
        .media_root
        .clone()
        .ok_or_else(|| err_invalid("Medya klasörü yapılandırılmadı."))?;
    let tool_folder = state
        .find_tool_folder(MediaTool::Mkvmerge)
        .ok_or_else(|| err_invalid("MKVToolNix (mkvmerge) aracı bulunamadı."))?;

    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        remux_mkv(&tool_folder, &root, &relative, &plan, &cancel)
            .map_err(|e| err_io(&format!("Remux hatası: {e:?}")))
    })
    .await
    .map_err(|_| err_io("Remux işlemi yarıda kesildi."))?
}

#[tauri::command]
pub async fn sync_development_internal_title(
    relative: String,
    state: State<'_, DevelopmentMedia>,
) -> Result<TitleSyncResult, AppError> {
    let root = state
        .media_root
        .clone()
        .ok_or_else(|| err_invalid("Medya klasörü yapılandırılmadı."))?;
    let tool_folder = state
        .find_tool_folder(MediaTool::Mkvpropedit)
        .ok_or_else(|| err_invalid("mkvpropedit aracı bulunamadı."))?;

    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        sync_internal_title(&tool_folder, &root, &relative, &cancel)
            .map_err(|e| err_io(&format!("Başlık eşitleme hatası: {e:?}")))
    })
    .await
    .map_err(|_| err_io("İşlem yarıda kesildi."))?
}

#[tauri::command]
pub async fn export_development_track(
    relative: String,
    track_id: u64,
    format_name: String,
    target: String,
    state: State<'_, DevelopmentMedia>,
) -> Result<ExportResult, AppError> {
    let root = state
        .media_root
        .clone()
        .ok_or_else(|| err_invalid("Medya klasörü yapılandırılmadı."))?;
    let tool_folder = state
        .find_tool_folder(MediaTool::Ffmpeg)
        .ok_or_else(|| err_invalid("FFmpeg aracı bulunamadı."))?;

    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        extract_track(
            &tool_folder,
            &root,
            &relative,
            track_id,
            &format_name,
            &target,
            &cancel,
        )
        .map_err(|e| err_io(&format!("Dışa aktarma hatası: {e:?}")))
    })
    .await
    .map_err(|_| err_io("Dışa aktarma işlemi yarıda kesildi."))?
}

#[tauri::command]
pub async fn merge_development_tracks(
    selections: Vec<MergeSelection>,
    target: String,
    state: State<'_, DevelopmentMedia>,
) -> Result<ExportResult, AppError> {
    let root = state
        .media_root
        .clone()
        .ok_or_else(|| err_invalid("Medya klasörü yapılandırılmadı."))?;
    let tool_folder = state
        .find_tool_folder(MediaTool::Ffmpeg)
        .ok_or_else(|| err_invalid("FFmpeg aracı bulunamadı."))?;

    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        merge_tracks(&tool_folder, &root, &selections, &target, &cancel)
            .map_err(|e| err_io(&format!("Parça birleştirme hatası: {e:?}")))
    })
    .await
    .map_err(|_| err_io("Birleştirme işlemi yarıda kesildi."))?
}

#[tauri::command]
pub async fn clip_development_video(
    relative: String,
    start_ms: u64,
    end_ms: u64,
    format_name: String,
    target: String,
    state: State<'_, DevelopmentMedia>,
) -> Result<ExportResult, AppError> {
    let root = state
        .media_root
        .clone()
        .ok_or_else(|| err_invalid("Medya klasörü yapılandırılmadı."))?;
    let tool_folder = state
        .find_tool_folder(MediaTool::Ffmpeg)
        .ok_or_else(|| err_invalid("FFmpeg aracı bulunamadı."))?;

    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        clip_video(
            &tool_folder,
            &root,
            &relative,
            start_ms,
            end_ms,
            &format_name,
            &target,
            &cancel,
        )
        .map_err(|e| err_io(&format!("Kesit alma hatası: {e:?}")))
    })
    .await
    .map_err(|_| err_io("Kesit alma işlemi yarıda kesildi."))?
}

#[tauri::command]
pub async fn stage_development_component(
    group: String,
    zip_relative: String,
    approved: bool,
    state: State<'_, DevelopmentMedia>,
) -> Result<ComponentInstallResult, AppError> {
    let media_root = state
        .media_root
        .clone()
        .ok_or_else(|| err_invalid("Medya klasörü yapılandırılmadı."))?;
    let tools_root = state
        .tools_root
        .clone()
        .ok_or_else(|| err_invalid("Yönetilen bileşen kök dizini yapılandırılmadı."))?;

    tauri::async_runtime::spawn_blocking(move || {
        let zip_path = media_root.join(&zip_relative);
        install_local_reviewed_zip(&group, &zip_path, approved, &tools_root)
            .map_err(|e| err_invalid(&format!("Bileşen kurulum hatası: {e:?}")))
    })
    .await
    .map_err(|_| err_io("Bileşen kurulumu yarıda kesildi."))?
}

#[tauri::command]
pub fn get_development_media_components(
    state: State<'_, DevelopmentMedia>,
) -> Result<MediaComponentsSummary, AppError> {
    let dummy = PathBuf::from("C:\\dummy_bundled");
    let bundled = state.tools_root.as_deref().unwrap_or(&dummy);
    Ok(check_components(bundled, &state.extra_tool_roots))
}
