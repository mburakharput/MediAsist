//! Local video preview streaming (`mediapreview:` URI scheme) and verified tool discovery
//! for Subtitle Studio, MKV Center, and Components.
#![cfg(windows)]

use crate::{
    contracts::{AppError, ErrorCode},
    file_safety::open_existing_file,
    media::{
        MediaTool,
        components::pinned_files,
        inspection::{demuxer, inspect_ffprobe},
        process,
    },
};
use std::{
    collections::HashMap,
    fs::{self, File},
    io::{Read, Seek, SeekFrom},
    path::{Path, PathBuf},
    process::Command,
    sync::{
        Mutex,
        atomic::{AtomicBool, AtomicU64, Ordering},
    },
    time::Duration,
};
use tauri::http::{Response, StatusCode};

#[derive(Clone)]
struct LeasedPreviewVideo {
    path: PathBuf,
    source_path: PathBuf,
    mime: &'static str,
    temp_file: bool,
}

pub struct StudioVideoPreviewState {
    next_id: AtomicU64,
    entries: Mutex<HashMap<String, LeasedPreviewVideo>>,
}

impl StudioVideoPreviewState {
    pub fn leased_source_path(&self, token: &str) -> Option<PathBuf> {
        self.entries
            .lock()
            .ok()?
            .get(token)
            .map(|e| e.source_path.clone())
    }
}

impl Default for StudioVideoPreviewState {
    fn default() -> Self {
        Self {
            next_id: AtomicU64::new(1),
            entries: Mutex::new(HashMap::new()),
        }
    }
}

impl Drop for StudioVideoPreviewState {
    fn drop(&mut self) {
        if let Ok(map) = self.entries.lock() {
            for entry in map.values() {
                if entry.temp_file {
                    let _ = fs::remove_file(&entry.path);
                }
            }
        }
    }
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct StudioVideoPreviewDto {
    pub url: String,
    pub token: String,
    pub file_name: String,
    pub duration_ms: i64,
    pub transcoded: bool,
    pub fallback_available: bool,
    pub clip_offset_ms: i64,
    pub clip_duration_ms: i64,
    #[serde(default)]
    pub native_player: bool,
    #[serde(default)]
    pub video_fps: Option<String>,
}

fn extract_video_fps(raw: &serde_json::Value) -> Option<String> {
    let streams = raw["streams"].as_array()?;
    let video = streams
        .iter()
        .find(|s| s["codec_type"].as_str() == Some("video"))?;
    let parse_rate = |s: &str| -> Option<f64> {
        let trimmed = s.trim();
        if let Some((num, den)) = trimmed.split_once('/') {
            let n: f64 = num.trim().parse().ok()?;
            let d: f64 = den.trim().parse().ok()?;
            if n > 0.0 && d > 0.0 { Some(n / d) } else { None }
        } else {
            let v: f64 = trimmed.parse().ok()?;
            (v > 0.0).then_some(v)
        }
    };
    let rate = video["avg_frame_rate"]
        .as_str()
        .and_then(parse_rate)
        .filter(|&r| (5.0..=240.0).contains(&r))
        .or_else(|| {
            video["r_frame_rate"]
                .as_str()
                .and_then(parse_rate)
                .filter(|&r| (5.0..=240.0).contains(&r))
        })?;
    let standard = [
        (24000.0 / 1001.0, "23.976"),
        (24.0, "24"),
        (25.0, "25"),
        (30000.0 / 1001.0, "29.97"),
        (30.0, "30"),
        (50.0, "50"),
        (60000.0 / 1001.0, "59.94"),
        (60.0, "60"),
    ];
    for (target, label) in standard {
        if (rate - target).abs() <= 0.015 {
            return Some(label.to_owned());
        }
    }
    let formatted = format!("{rate:.3}");
    Some(formatted.trim_end_matches('0').trim_end_matches('.').to_owned())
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

/// Verifies that `folder` contains all required executables of `group` matching
/// `pinned_files(group)` SHA-256 hashes while holding file handles open.
pub fn verify_pinned_tool_folder(
    group: &str,
    folder: &Path,
) -> Option<Vec<crate::file_safety::OpenedFile>> {
    let pins = pinned_files(group)?;
    let required: &[&str] = match group {
        "ffmpeg" => &["ffmpeg.exe", "ffprobe.exe"],
        "mkvtoolnix" => &["mkvmerge.exe", "mkvpropedit.exe", "mkvextract.exe"],
        "7zip" => &["7z.exe", "7z.dll"],
        _ => return None,
    };
    let cancel = AtomicBool::new(false);
    let mut opened = Vec::with_capacity(required.len());
    for &name in required {
        let mut file = open_existing_file(folder, name).ok()?;
        let hash: String = file
            .fingerprint(&cancel)
            .ok()?
            .sha256
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect();
        if pins.get(name) != Some(&hash) {
            return None;
        }
        opened.push(file);
    }
    Some(opened)
}

/// Discovers a verified folder for `ffmpeg`, `mkvtoolnix`, or `7zip`, checking
/// any explicit user override first, then MediAsist managed components, then
/// standard local Windows installations (Program Files / WinGet).
pub fn discover_verified_tool_folder(group: &str, manual_override: Option<&Path>) -> Option<PathBuf> {
    let mut candidates = Vec::new();
    if let Some(dir) = manual_override {
        candidates.push(dir.to_path_buf());
    }
    if let Some(local) = std::env::var_os("LOCALAPPDATA").map(PathBuf::from) {
        candidates.push(local.join("MediAsist").join("components").join(group));
        candidates.push(
            local
                .join("com.mediasist.desktop.next")
                .join("components")
                .join(group),
        );
        if group == "ffmpeg" {
            let winget_pkgs = local.join("Microsoft").join("WinGet").join("Packages");
            if let Ok(entries) = fs::read_dir(&winget_pkgs) {
                for entry in entries.flatten() {
                    let pkg_name = entry.file_name().to_string_lossy().into_owned();
                    if pkg_name.starts_with("Gyan.FFmpeg")
                        && let Ok(sub_entries) = fs::read_dir(entry.path())
                    {
                        for sub in sub_entries.flatten() {
                            let bin = sub.path().join("bin");
                            if bin.is_dir() {
                                candidates.push(bin);
                            }
                        }
                    }
                }
            }
        }
    }
    for env_key in ["ProgramFiles", "ProgramW6432"] {
        if let Some(pf) = std::env::var_os(env_key).map(PathBuf::from) {
            match group {
                "ffmpeg" => {
                    candidates.push(pf.join("FFmpeg").join("bin"));
                    candidates.push(pf.join("FFmpeg"));
                }
                "mkvtoolnix" => candidates.push(pf.join("MKVToolNix")),
                "7zip" => candidates.push(pf.join("7-Zip")),
                _ => {}
            }
        }
    }
    candidates
        .into_iter()
        .find(|folder| verify_pinned_tool_folder(group, folder).is_some())
}

fn is_webview_direct_playable(ext: &str, report: &serde_json::Value) -> bool {
    if !matches!(ext, "mp4" | "m4v" | "webm" | "mkv") {
        return false;
    }
    let Some(streams) = report["streams"].as_array() else {
        return false;
    };
    let mut has_ok_video = false;
    let mut audio_ok = true;
    for stream in streams {
        match stream["codec_type"].as_str() {
            Some("video") => {
                let codec = stream["codec_name"].as_str().unwrap_or_default();
                let ok = match ext {
                    "mp4" | "m4v" => matches!(codec, "h264" | "hevc" | "vp8" | "vp9" | "av1"),
                    "webm" => matches!(codec, "vp8" | "vp9" | "av1"),
                    "mkv" => matches!(codec, "h264" | "vp8" | "vp9" | "av1"),
                    _ => false,
                };
                if ok {
                    has_ok_video = true;
                }
            }
            Some("audio") => {
                let codec = stream["codec_name"].as_str().unwrap_or_default();
                let ok = if ext == "webm" {
                    matches!(codec, "opus" | "vorbis")
                } else {
                    matches!(codec, "aac" | "mp3" | "opus" | "vorbis" | "flac")
                };
                if !ok {
                    audio_ok = false;
                }
            }
            _ => {}
        }
    }
    has_ok_video && audio_ok
}

fn preview_cache_path(
    prefix: &str,
    source_root: &Path,
    source_name: &str,
) -> Result<(PathBuf, bool), String> {
    let preferred_dir = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir)
        .join("MediAsist")
        .join("Oturumlar")
        .join("onizleme");
    let scratch_dir = if fs::create_dir_all(&preferred_dir).is_ok() {
        preferred_dir
    } else {
        let fallback = std::env::temp_dir().join("MediAsist-onizleme");
        fs::create_dir_all(&fallback)
            .map_err(|e| format!("Önizleme önbellek klasörü oluşturulamadı: {e}"))?;
        fallback
    };

    let cache_key = fs::metadata(source_root.join(source_name)).ok().map(|m| {
        let mtime = m
            .modified()
            .ok()
            .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
            .map(|d| d.as_secs())
            .unwrap_or(0);
        format!("{prefix}-{source_name}-{}-{mtime}", m.len())
    });
    if let Some(key) = cache_key {
        let mut h: u64 = 0xcbf29ce484222325;
        for b in key.as_bytes() {
            h ^= u64::from(*b);
            h = h.wrapping_mul(0x100000001b3);
        }
        let cached = scratch_dir.join(format!("{prefix}-{h:016x}.mp4"));
        Ok((cached, true))
    } else {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        Ok((scratch_dir.join(format!("{prefix}-{nanos:x}.mp4")), false))
    }
}

fn first_stream_codec<'a>(report: &'a serde_json::Value, kind: &str) -> &'a str {
    report["streams"]
        .as_array()
        .and_then(|arr| {
            arr.iter()
                .find(|s| s["codec_type"].as_str() == Some(kind))
                .and_then(|s| s["codec_name"].as_str())
        })
        .unwrap_or_default()
}

const PREVIEW_WINDOW_SECS: i64 = 25;

fn base_ffmpeg_cmd(
    ffmpeg_dir: &Path,
    format: &str,
    source_path: &Path,
    start_ms: Option<i64>,
    hwaccel: bool,
) -> Command {
    let exe = MediaTool::Ffmpeg.layout().1;
    let mut cmd = Command::new(ffmpeg_dir.join(exe));
    cmd.current_dir(ffmpeg_dir).env_clear();
    for env_key in ["SystemRoot", "WINDIR"] {
        if let Some(val) = std::env::var_os(env_key) {
            cmd.env(env_key, val);
        }
    }
    cmd.args([
        "-nostdin",
        "-y",
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
    ]);
    if hwaccel {
        cmd.args(["-hwaccel", "auto"]);
    }
    if let Some(ms) = start_ms.filter(|&v| v > 0) {
        let secs = (ms as f64) / 1000.0;
        cmd.args(["-ss", &format!("{secs:.3}")]);
    }
    cmd.args(["-f", format]);
    if format == "mov" {
        cmd.args(["-enable_drefs", "0"]);
    }
    cmd.arg("-i")
        .arg(source_path)
        .args(["-map", "0:v:0", "-map", "0:a:0?", "-sn", "-dn"]);
    cmd
}

/// Instant stream-copy remux (no video re-encoding): finishes in ~0.5–1.5s for H.264 MKV.
fn fast_remux_preview_mp4(
    ffmpeg_dir: &Path,
    source_root: &Path,
    source_name: &str,
    report: &serde_json::Value,
    cancel: &AtomicBool,
) -> Result<(PathBuf, bool), String> {
    let format = demuxer(source_name).ok_or("Desteklenmeyen video kapsayıcısı.")?;
    let video_codec = first_stream_codec(report, "video");
    if video_codec != "h264" {
        return Err("Hızlı akış kopyalama yalnızca H.264 için kullanılır.".to_owned());
    }
    let _src = open_existing_file(source_root, source_name)
        .map_err(|_| "Kaynak video dosyası açılamadı.")?;
    let _tools = verify_pinned_tool_folder("ffmpeg", ffmpeg_dir)
        .ok_or("Onaylı FFmpeg ve FFprobe bulunamadı.")?;

    let (out_path, is_cached_key) = preview_cache_path("remux", source_root, source_name)?;
    if is_cached_key
        && out_path.is_file()
        && fs::metadata(&out_path).map(|m| m.len() > 1024).unwrap_or(false)
    {
        return Ok((out_path, false));
    }

    let audio_codec = first_stream_codec(report, "audio");
    let mut cmd = base_ffmpeg_cmd(ffmpeg_dir, format, &source_root.join(source_name), None, false);
    cmd.args(["-c:v", "copy"]);
    if matches!(audio_codec, "aac" | "mp3") {
        cmd.args(["-c:a", "copy"]);
    } else if !audio_codec.is_empty() {
        cmd.args(["-c:a", "aac", "-ac", "2", "-b:a", "128k"]);
    }
    cmd.args(["-movflags", "+faststart"]).arg(&out_path);

    if let Err(err) = process::run(cmd, Duration::from_secs(120), 2 * 1024 * 1024, cancel) {
        let _ = fs::remove_file(&out_path);
        return Err(format!("Hızlı video remux tamamlanamadı: {err:?}"));
    }
    Ok((out_path, !is_cached_key))
}

/// Instant 60-second GPU-first H.264 window transcode (~0.3–0.6s for 10-bit HEVC/x265 MKV).
fn transcode_preview_window(
    ffmpeg_dir: &Path,
    source_root: &Path,
    source_name: &str,
    report: &serde_json::Value,
    start_ms: i64,
    window_secs: i64,
    cancel: &AtomicBool,
) -> Result<(PathBuf, bool), String> {
    let format = demuxer(source_name).ok_or("Desteklenmeyen video kapsayıcısı.")?;
    let _src = open_existing_file(source_root, source_name)
        .map_err(|_| "Kaynak video dosyası açılamadı.")?;
    let _tools = verify_pinned_tool_folder("ffmpeg", ffmpeg_dir)
        .ok_or("Onaylı FFmpeg ve FFprobe bulunamadı.")?;

    let prefix = format!("win2-{}-{window_secs}", start_ms.max(0) / 1000);
    let (out_path, is_cached_key) = preview_cache_path(&prefix, source_root, source_name)?;
    if is_cached_key
        && out_path.is_file()
        && fs::metadata(&out_path).map(|m| m.len() > 1024).unwrap_or(false)
    {
        return Ok((out_path, false));
    }

    let audio_codec = first_stream_codec(report, "audio");
    let source_path = source_root.join(source_name);
    let window_str = window_secs.to_string();

    // Try fast GPU hardware encoders first (NVENC -> QSV -> MediaFoundation -> AMF), then fast CPU.
    // Always convert 10-bit inputs to 8-bit yuv420p inside -vf and disable B-frames (-bf 0) for
    // rock-solid spec-compliant H.264 MP4 playback in Chromium/WebView2.
    let encoder_attempts: &[&[&str]] = &[
        &["-vf", "scale=-2:min(ih\\,480),format=yuv420p", "-c:v", "h264_nvenc", "-preset", "p1", "-rc", "vbr", "-cq", "26", "-profile:v", "main", "-bf", "0", "-g", "24"],
        &["-vf", "scale=-2:min(ih\\,480),format=yuv420p", "-c:v", "h264_qsv", "-preset", "veryfast", "-global_quality", "26", "-bf", "0", "-g", "24"],
        &["-vf", "scale=-2:min(ih\\,480),format=yuv420p", "-c:v", "h264_mf", "-g", "24"],
        &["-vf", "scale=-2:min(ih\\,480),format=yuv420p", "-c:v", "h264_amf", "-quality", "speed", "-rc", "cqp", "-qp_i", "26", "-qp_p", "26", "-g", "24"],
        &[
            "-vf", "scale=-2:min(ih\\,360),format=yuv420p",
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-tune", "fastdecode",
            "-profile:v", "main",
            "-bf", "0",
            "-crf", "26",
            "-g", "24",
            "-threads", "0",
        ],
    ];

    let mut last_err = String::new();
    for (idx, video_args) in encoder_attempts.iter().enumerate() {
        let use_hwaccel = idx < 3;
        let mut cmd = base_ffmpeg_cmd(ffmpeg_dir, format, &source_path, Some(start_ms), use_hwaccel);
        if window_secs > 0 {
            cmd.args(["-t", &window_str]);
        }
        cmd.args(*video_args);
        if matches!(audio_codec, "aac" | "mp3") {
            cmd.args(["-c:a", "copy"]);
        } else if !audio_codec.is_empty() {
            cmd.args(["-c:a", "aac", "-ac", "2", "-b:a", "96k"]);
        }
        cmd.args(["-avoid_negative_ts", "make_zero", "-movflags", "+faststart"])
            .arg(&out_path);

        let timeout = if window_secs > 0 { Duration::from_secs(90) } else { Duration::from_secs(600) };
        match process::run(cmd, timeout, 2 * 1024 * 1024, cancel) {
            Ok(_) if out_path.is_file() && fs::metadata(&out_path).map(|m| m.len() > 1024).unwrap_or(false) => {
                return Ok((out_path, !is_cached_key));
            }
            Ok(_) => {
                let _ = fs::remove_file(&out_path);
                last_err = "Önizleme çıktısı boş oluştu.".to_owned();
            }
            Err(err) => {
                let _ = fs::remove_file(&out_path);
                last_err = format!("Video önizleme akışı hazırlanamadı: {err:?}");
            }
        }
    }
    Err(last_err)
}

fn full_h264_cache_if_ready(source_root: &Path, source_name: &str) -> Option<PathBuf> {
    let (cached, is_key) = preview_cache_path("full2", source_root, source_name).ok()?;
    if is_key && cached.is_file() && fs::metadata(&cached).map(|m| m.len() > 1024).unwrap_or(false) {
        Some(cached)
    } else {
        None
    }
}

pub fn prepare_video_preview(
    state: &StudioVideoPreviewState,
    video_path: &Path,
    manual_ffmpeg: Option<&Path>,
) -> Result<StudioVideoPreviewDto, AppError> {
    let file_name = video_path
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| err_invalid("Geçerli bir yerel video dosyası seçin."))?
        .to_owned();
    let root = video_path
        .parent()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| err_invalid("Video klasörü okunamadı."))?;
    let _lease = open_existing_file(root, &file_name)
        .map_err(|_| err_invalid("Seçilen video dosyası açılamadı."))?;

    let ext = video_path
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or_default()
        .to_ascii_lowercase();
    let cancel = AtomicBool::new(false);

    let use_native_vlc = crate::native_player::find_libvlc_dir().is_some();

    let (serve_path, mime, duration_ms, video_fps, transcoded, temp_file, transcoded_h264, clip_offset_ms, clip_duration_ms) =
        if use_native_vlc {
            let (dur_ms, vfps) = if let Some(ffmpeg_dir) = discover_verified_tool_folder("ffmpeg", manual_ffmpeg)
                && let Ok(report) = inspect_ffprobe(&ffmpeg_dir, root, &file_name, &cancel)
            {
                let dur_sec = report.raw["format"]["duration"]
                    .as_f64()
                    .or_else(|| report.raw["format"]["duration"].as_str()?.parse::<f64>().ok())
                    .unwrap_or(0.0);
                ((dur_sec * 1000.0).round() as i64, extract_video_fps(&report.raw))
            } else {
                (0, None)
            };
            (video_path.to_path_buf(), "video/x-matroska", dur_ms, vfps, false, false, false, 0, 0)
        } else if let Some(ffmpeg_dir) = discover_verified_tool_folder("ffmpeg", manual_ffmpeg) {
            let report = inspect_ffprobe(&ffmpeg_dir, root, &file_name, &cancel)
                .map_err(|e| err_io(&format!("Video bilgisi okunamadı: {e:?}")))?;
            let vfps = extract_video_fps(&report.raw);
            let dur_sec = report.raw["format"]["duration"]
                .as_f64()
                .or_else(|| report.raw["format"]["duration"].as_str()?.parse::<f64>().ok())
                .unwrap_or(0.0);
            let dur_ms = (dur_sec * 1000.0).round() as i64;
            if is_webview_direct_playable(&ext, &report.raw) {
                let mime = match ext.as_str() {
                    "webm" => "video/webm",
                    "mkv" => "video/x-matroska",
                    _ => "video/mp4",
                };
                (video_path.to_path_buf(), mime, dur_ms, vfps, false, false, false, 0, 0)
            } else if let Ok((mp4, is_temp)) =
                fast_remux_preview_mp4(&ffmpeg_dir, root, &file_name, &report.raw, &cancel)
            {
                (mp4, "video/mp4", dur_ms, vfps, true, is_temp, false, 0, 0)
            } else if let Some(full_mp4) = full_h264_cache_if_ready(root, &file_name) {
                (full_mp4, "video/mp4", dur_ms, vfps, true, false, true, 0, 0)
            } else {
                let win_ms = if dur_ms > 0 {
                    (PREVIEW_WINDOW_SECS * 1000).min(dur_ms)
                } else {
                    PREVIEW_WINDOW_SECS * 1000
                };
                let (mp4, is_temp) = transcode_preview_window(
                    &ffmpeg_dir,
                    root,
                    &file_name,
                    &report.raw,
                    0,
                    PREVIEW_WINDOW_SECS,
                    &cancel,
                )
                .map_err(|m| err_io(&m))?;
                let effective_win = if dur_ms > 0 && dur_ms <= PREVIEW_WINDOW_SECS * 1000 { 0 } else { win_ms };
                (mp4, "video/mp4", dur_ms, vfps, true, is_temp, true, 0, effective_win)
            }
        } else if matches!(ext.as_str(), "mp4" | "m4v" | "webm" | "mkv") {
            let mime = match ext.as_str() {
                "webm" => "video/webm",
                "mkv" => "video/x-matroska",
                _ => "video/mp4",
            };
            (video_path.to_path_buf(), mime, 0, None, false, false, false, 0, 0)
        } else {
            return Err(err_invalid(
                "MKV/AVI video önizlemesi için onaylı FFmpeg bileşeni gerekli.",
            ));
        };

    let id = state.next_id.fetch_add(1, Ordering::Relaxed);
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let token = format!("v{id}-{nanos:x}");
    let mut map = state
        .entries
        .lock()
        .map_err(|_| err_io("Video önizleme durumu güncellenemedi."))?;
    if map.len() >= 8 {
        let keys: Vec<String> = map.keys().cloned().collect();
        for k in keys {
            if let Some(old) = map.remove(&k)
                && old.temp_file
            {
                let _ = fs::remove_file(&old.path);
            }
        }
    }
    map.insert(
        token.clone(),
        LeasedPreviewVideo {
            path: serve_path,
            source_path: video_path.to_path_buf(),
            mime,
            temp_file,
        },
    );

    Ok(StudioVideoPreviewDto {
        url: format!("http://mediapreview.localhost/{token}"),
        token,
        file_name,
        duration_ms,
        transcoded,
        fallback_available: !transcoded_h264 && !use_native_vlc,
        clip_offset_ms,
        clip_duration_ms,
        native_player: use_native_vlc,
        video_fps,
    })
}

/// Instant 60-second seek window for an already-leased preview video (~0.3–0.6s).
pub fn seek_leased_preview_window(
    state: &StudioVideoPreviewState,
    token: &str,
    start_ms: i64,
    manual_ffmpeg: Option<&Path>,
) -> Result<StudioVideoPreviewDto, AppError> {
    let source_path = {
        let map = state
            .entries
            .lock()
            .map_err(|_| err_io("Video önizleme durumu okunamadı."))?;
        let entry = map
            .get(token)
            .ok_or_else(|| err_invalid("Önizleme oturumu bulunamadı; videoyu yeniden seçin."))?;
        entry.source_path.clone()
    };

    let file_name = source_path
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| err_invalid("Geçerli bir yerel video dosyası bulunamadı."))?
        .to_owned();
    let root = source_path
        .parent()
        .filter(|p| p.is_absolute())
        .ok_or_else(|| err_invalid("Video klasörü okunamadı."))?;
    let ffmpeg_dir = discover_verified_tool_folder("ffmpeg", manual_ffmpeg)
        .ok_or_else(|| err_invalid("H.264 uyumlu önizleme için onaylı FFmpeg bileşeni gerekli."))?;
    let cancel = AtomicBool::new(false);
    let report = inspect_ffprobe(&ffmpeg_dir, root, &file_name, &cancel)
        .map_err(|e| err_io(&format!("Video bilgisi okunamadı: {e:?}")))?;
    let dur_sec = report.raw["format"]["duration"]
        .as_f64()
        .or_else(|| report.raw["format"]["duration"].as_str()?.parse::<f64>().ok())
        .unwrap_or(0.0);
    let duration_ms = (dur_sec * 1000.0).round() as i64;
    let clamped_start = if duration_ms > 0 {
        start_ms.clamp(0, (duration_ms - 1000).max(0))
    } else {
        start_ms.max(0)
    };
    let (mp4, is_temp, clip_offset_ms, clip_duration_ms) =
        if let Some(full_mp4) = full_h264_cache_if_ready(root, &file_name) {
            // Full background H.264 movie is ready: switch seamlessly to full-movie native seeking!
            (full_mp4, false, 0, 0)
        } else {
            let (win_mp4, win_temp) = transcode_preview_window(
                &ffmpeg_dir,
                root,
                &file_name,
                &report.raw,
                clamped_start,
                PREVIEW_WINDOW_SECS,
                &cancel,
            )
            .map_err(|m| err_io(&m))?;
            let win_dur = if duration_ms > 0 {
                (PREVIEW_WINDOW_SECS * 1000).min((duration_ms - clamped_start).max(1000))
            } else {
                PREVIEW_WINDOW_SECS * 1000
            };
            (win_mp4, win_temp, clamped_start, win_dur)
        };

    let id = state.next_id.fetch_add(1, Ordering::Relaxed);
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let next_token = format!("v{id}-{nanos:x}");
    let mut map = state
        .entries
        .lock()
        .map_err(|_| err_io("Video önizleme durumu güncellenemedi."))?;
    map.insert(
        next_token.clone(),
        LeasedPreviewVideo {
            path: mp4,
            source_path,
            mime: "video/mp4",
            temp_file: is_temp,
        },
    );

    Ok(StudioVideoPreviewDto {
        url: format!("http://mediapreview.localhost/{next_token}"),
        token: next_token,
        file_name,
        duration_ms,
        transcoded: true,
        fallback_available: false,
        clip_offset_ms,
        clip_duration_ms,
        native_player: false,
        video_fps: extract_video_fps(&report.raw),
    })
}

/// Automatic GPU-first H.264 fallback for an already-leased preview video if WebView2
/// reports a codec decode error.
pub fn transcode_leased_preview_fallback(
    state: &StudioVideoPreviewState,
    token: &str,
    manual_ffmpeg: Option<&Path>,
) -> Result<StudioVideoPreviewDto, AppError> {
    seek_leased_preview_window(state, token, 0, manual_ffmpeg)
}

fn parse_byte_range(header: &str, total_len: u64) -> Option<(u64, u64)> {
    let spec = header.trim().strip_prefix("bytes=")?;
    let (start_s, end_s) = spec.split_once('-')?;
    if start_s.is_empty() {
        let suffix: u64 = end_s.trim().parse().ok()?;
        if suffix == 0 || total_len == 0 {
            return None;
        }
        let start = total_len.saturating_sub(suffix);
        Some((start, total_len - 1))
    } else {
        let start: u64 = start_s.trim().parse().ok()?;
        if start >= total_len {
            return None;
        }
        let end = if end_s.trim().is_empty() {
            (start + 2 * 1024 * 1024 - 1).min(total_len - 1)
        } else {
            end_s.trim().parse::<u64>().ok()?.min(total_len - 1)
        };
        (start <= end).then_some((start, end))
    }
}

pub fn serve_mediapreview_request<R: tauri::Runtime>(
    ctx: tauri::UriSchemeContext<'_, R>,
    request: tauri::http::Request<Vec<u8>>,
) -> Response<Vec<u8>> {
    use tauri::Manager;
    let not_found = || {
        Response::builder()
            .status(StatusCode::NOT_FOUND)
            .header("Content-Type", "text/plain; charset=utf-8")
            .body(b"Not Found".to_vec())
            .unwrap()
    };

    let raw_path = request.uri().path().trim_matches('/');
    if raw_path.is_empty() || raw_path.contains('/') || raw_path.contains("..") {
        return not_found();
    }
    let Some(state) = ctx.app_handle().try_state::<StudioVideoPreviewState>() else {
        return not_found();
    };
    let entry = {
        let Ok(map) = state.entries.lock() else {
            return not_found();
        };
        let Some(found) = map.get(raw_path).cloned() else {
            return not_found();
        };
        found
    };

    let Ok(mut file) = File::open(&entry.path) else {
        return not_found();
    };
    let Ok(meta) = file.metadata() else {
        return not_found();
    };
    let total_len = meta.len();
    if total_len == 0 {
        return not_found();
    }

    let range_hdr = request
        .headers()
        .get("range")
        .or_else(|| request.headers().get("Range"))
        .and_then(|v| v.to_str().ok());

    if let Some(range_str) = range_hdr {
        let Some((start, end)) = parse_byte_range(range_str, total_len) else {
            return Response::builder()
                .status(StatusCode::RANGE_NOT_SATISFIABLE)
                .header("Content-Range", format!("bytes */{total_len}"))
                .body(Vec::new())
                .unwrap();
        };
        let capped_end = end.min(start + 8 * 1024 * 1024 - 1).min(total_len - 1);
        let chunk_len = (capped_end - start + 1) as usize;
        if file.seek(SeekFrom::Start(start)).is_err() {
            return not_found();
        }
        let mut buf = vec![0u8; chunk_len];
        if file.read_exact(&mut buf).is_err() {
            return not_found();
        }
        return Response::builder()
            .status(StatusCode::PARTIAL_CONTENT)
            .header("Content-Type", entry.mime)
            .header("Accept-Ranges", "bytes")
            .header(
                "Content-Range",
                format!("bytes {start}-{capped_end}/{total_len}"),
            )
            .header("Content-Length", chunk_len.to_string())
            .header("Access-Control-Allow-Origin", "*")
            .body(buf)
            .unwrap();
    }

    let initial_len = total_len.min(24 * 1024 * 1024) as usize;
    let mut buf = vec![0u8; initial_len];
    if file.read_exact(&mut buf).is_err() {
        return not_found();
    }
    if (initial_len as u64) < total_len {
        return Response::builder()
            .status(StatusCode::PARTIAL_CONTENT)
            .header("Content-Type", entry.mime)
            .header("Accept-Ranges", "bytes")
            .header(
                "Content-Range",
                format!("bytes 0-{}/{total_len}", initial_len - 1),
            )
            .header("Content-Length", initial_len.to_string())
            .header("Access-Control-Allow-Origin", "*")
            .body(buf)
            .unwrap();
    }
    Response::builder()
        .status(StatusCode::OK)
        .header("Content-Type", entry.mime)
        .header("Accept-Ranges", "bytes")
        .header("Content-Length", total_len.to_string())
        .header("Access-Control-Allow-Origin", "*")
        .body(buf)
        .unwrap()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn byte_range_parser_handles_open_bounded_and_suffix_ranges() {
        assert_eq!(parse_byte_range("bytes=0-1023", 5000), Some((0, 1023)));
        assert_eq!(parse_byte_range("bytes=4000-", 5000), Some((4000, 4999)));
        assert_eq!(parse_byte_range("bytes=-500", 5000), Some((4500, 4999)));
        assert_eq!(parse_byte_range("bytes=6000-7000", 5000), None);
    }
}
