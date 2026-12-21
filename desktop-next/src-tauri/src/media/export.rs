//! Read-only media extraction, multi-source track merging and precise clip export.
//! Mirrors `uygulama/MedyaDisAktarim.py`: argument arrays, post-render FFprobe
//! validation, fsync, source-unchanged verification and atomic publish.

use super::{
    MediaTool, ToolProcessError,
    inspection::{InspectionError, inspect_ffprobe},
    process,
    remux::sha256_file,
};
use crate::file_safety::{ExistingPathError, FingerprintError, PublishError, open_existing_file, open_parent, publish_prepared};
use std::{
    collections::HashSet,
    fs::{self, OpenOptions},
    path::{Path, PathBuf},
    process::Command,
    sync::atomic::{AtomicBool, AtomicU64, Ordering},
    time::Duration,
};

const TEXT_SUBTITLES: &[&str] = &["subrip", "ass", "ssa", "webvtt", "mov_text", "text"];

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ExportResult {
    pub output_path: String,
    pub bytes: u64,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MergeSelection {
    pub relative: String,
    pub track_id: u64,
}

#[derive(Debug)]
pub enum ExportError {
    Inspection(InspectionError),
    Process(ToolProcessError),
    Path(ExistingPathError),
    Io(std::io::Error),
    InvalidFormat(String),
    BitmapSubtitleRequiresOcr,
    TrackNotFound(u64),
    DuplicateSelection,
    TargetAlreadyExists,
    TargetOverwritesSource,
    OutputInvalid(String),
    SourceChanged,
}

fn format_spec(
    kind: &str,
    format_name: &str,
) -> Option<(&'static str, &'static [&'static str], &'static str)> {
    match kind {
        "audio" => match format_name {
            "MP3" => Some(("mp3", &["-c:a", "libmp3lame", "-b:a", "192k"], "mp3")),
            "WAV" => Some(("wav", &["-c:a", "pcm_s16le"], "wav")),
            "Opus" => Some(("opus", &["-c:a", "libopus", "-b:a", "192k"], "opus")),
            "AC3" => Some(("ac3", &["-c:a", "ac3", "-b:a", "448k"], "ac3")),
            "FLAC" => Some(("flac", &["-c:a", "flac"], "flac")),
            "AAC / M4A" | "AAC" | "M4A" => Some(("m4a", &["-c:a", "aac", "-b:a", "192k"], "ipod")),
            "Özgün ses" | "Original" => Some(("mka", &["-c:a", "copy"], "matroska")),
            _ => None,
        },
        "video" => match format_name {
            "MP4" => Some((
                "mp4",
                &[
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                ],
                "mp4",
            )),
            "MKV" | "Özgün görüntü" | "Original" => Some(("mkv", &["-c:v", "copy"], "matroska")),
            "AVI" => Some(("avi", &["-c:v", "mpeg4", "-q:v", "3", "-pix_fmt", "yuv420p"], "avi")),
            "MPEG" => Some(("mpeg", &["-c:v", "mpeg2video", "-q:v", "3", "-pix_fmt", "yuv420p"], "mpeg")),
            _ => None,
        },
        "subtitles" | "subtitle" => match format_name {
            "SRT" => Some(("srt", &["-c:s", "srt"], "srt")),
            "ASS" => Some(("ass", &["-c:s", "ass"], "ass")),
            "WebVTT" => Some(("vtt", &["-c:s", "webvtt"], "webvtt")),
            "Özgün altyazı" | "Original" => Some(("mks", &["-c:s", "copy"], "matroska")),
            _ => None,
        },
        _ => None,
    }
}

fn canonical_stream_kind(kind: &str) -> Option<&'static str> {
    match kind {
        "video" => Some("video"),
        "audio" => Some("audio"),
        "subtitle" | "subtitles" => Some("subtitle"),
        _ => None,
    }
}

fn generate_token() -> String {
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    static NEXT_STAGE: AtomicU64 = AtomicU64::new(0);
    let seq = NEXT_STAGE.fetch_add(1, Ordering::Relaxed);
    format!("{}-{now:x}-{seq:x}", std::process::id())
}

fn validate_target_relative(
    root: &Path,
    target_relative: &str,
    suffix: &str,
    source_relatives: &[String],
) -> Result<PathBuf, ExportError> {
    if target_relative.is_empty()
        || Path::new(target_relative).is_absolute()
        || Path::new(target_relative)
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        return Err(ExportError::InvalidFormat("Geçersiz çıktı yolu.".into()));
    }
    let rel_path = Path::new(target_relative);
    if !rel_path
        .extension()
        .is_some_and(|e| e.eq_ignore_ascii_case(suffix))
    {
        return Err(ExportError::InvalidFormat(format!(
            "Çıktı uzantısı .{suffix} olmalı."
        )));
    }
    let norm_target = target_relative.replace('\\', "/").to_lowercase();
    for src in source_relatives {
        if src.replace('\\', "/").to_lowercase() == norm_target {
            return Err(ExportError::TargetOverwritesSource);
        }
    }
    let target_full = root.join(rel_path);
    if target_full.exists() || fs::symlink_metadata(&target_full).is_ok() {
        return Err(ExportError::TargetAlreadyExists);
    }
    if let Some(parent) = target_full.parent()
        && !parent.is_dir()
    {
        return Err(ExportError::InvalidFormat(
            "Çıktı klasörü bulunamadı.".into(),
        ));
    }
    Ok(target_full)
}

#[allow(clippy::too_many_arguments)]
fn render_validated(
    tool_dir: &Path,
    root: &Path,
    output_root: &Path,
    source_relatives: &[String],
    target_relative: &str,
    suffix: &str,
    ffmpeg_args: &[String],
    muxer: &str,
    expected_kinds: &[&str],
    cancel: &AtomicBool,
) -> Result<ExportResult, ExportError> {
    // The same basename is valid in a different folder. Existing destinations,
    // including the source itself, are still rejected and publication is exclusive.
    let source_names = if root == output_root { source_relatives } else { &[] };
    let target_full = validate_target_relative(output_root, target_relative, suffix, source_names)?;
    // Retain checked directory handles throughout rendering and publication.
    let (_, _output_directories) = open_parent(output_root, target_relative, false)
        .map_err(ExportError::Path)?;
    if cancel.load(Ordering::Relaxed) {
        return Err(ExportError::Process(ToolProcessError::Cancelled));
    }

    // Acquire leases and fingerprints for all sources
    let mut leases = Vec::with_capacity(source_relatives.len());
    let mut fingerprints = Vec::with_capacity(source_relatives.len());
    for rel in source_relatives {
        let lease = open_existing_file(root, rel).map_err(ExportError::Path)?;
        let full = root.join(rel);
        let meta = fs::metadata(&full).map_err(ExportError::Io)?;
        let hash = sha256_file(&full).map_err(ExportError::Io)?;
        leases.push(lease);
        fingerprints.push((full, meta.len(), meta.modified().ok(), hash));
    }

    let executable = MediaTool::Ffmpeg.layout().1;
    let _ffmpeg_lease = open_existing_file(tool_dir, executable).map_err(ExportError::Path)?;

    let rel_parent = Path::new(target_relative)
        .parent()
        .unwrap_or_else(|| Path::new(""));
    // An exclusively created staging directory prevents concurrent exports from
    // sharing a temporary filename or deleting a pre-existing temporary file.
    let stage_rel = loop {
        let rel = rel_parent.join(format!(".MediAsist-export-{}", generate_token()));
        match fs::create_dir(output_root.join(&rel)) {
            Ok(()) => break rel,
            Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(ExportError::Io(error)),
        }
    };
    let stage_full = output_root.join(&stage_rel);
    let temp_rel = stage_rel.join(format!("output.{suffix}"));
    let temp_full = output_root.join(&temp_rel);
    let temp_rel_str = temp_rel.to_string_lossy().into_owned();
    let stage_directories = match open_parent(output_root, &temp_rel_str, false) {
        Ok((_, handles)) => handles,
        Err(error) => {
            let _ = fs::remove_dir(&stage_full);
            return Err(ExportError::Path(error));
        }
    };

    let result = (|| -> Result<ExportResult, ExportError> {
        let mut command = Command::new(tool_dir.join(executable));
        command.current_dir(tool_dir).env_clear();
        if let Some(system_root) = std::env::var_os("SystemRoot") {
            command.env("SystemRoot", system_root);
        }

        command.arg("-nostdin").arg("-v").arg("error").arg("-n");
        for arg in ffmpeg_args {
            command.arg(arg);
        }
        command.arg("-f").arg(muxer).arg(&temp_full);

        process::run(command, Duration::from_secs(7200), 8 * 1024 * 1024, cancel)
            .map_err(ExportError::Process)?;

        let temp_meta = fs::metadata(&temp_full).map_err(ExportError::Io)?;
        if temp_meta.len() == 0 {
            return Err(ExportError::OutputInvalid(
                "Medya çıktısı boş; dosya yayımlanmadı.".into(),
            ));
        }

        // Validate staged output streams via FFprobe (mirrors MedyaDisAktarim.py::render lines 96-99)
        let staged_probe = inspect_ffprobe(tool_dir, output_root, &temp_rel_str, cancel)
            .map_err(ExportError::Inspection)?;
        let mut actual_kinds: Vec<&str> = staged_probe
            .tracks
            .iter()
            .filter_map(|t| canonical_stream_kind(&t.kind))
            .collect();
        actual_kinds.sort_unstable();

        let mut expected_sorted: Vec<&str> = expected_kinds
            .iter()
            .filter_map(|k| canonical_stream_kind(k))
            .collect();
        expected_sorted.sort_unstable();

        if actual_kinds != expected_sorted {
            return Err(ExportError::OutputInvalid(
                "Çıktı parçaları seçilen planla uyuşmuyor; dosya yayımlanmadı.".into(),
            ));
        }

        for (full, init_len, init_mtime, init_hash) in &fingerprints {
            let meta = fs::metadata(full).map_err(ExportError::Io)?;
            if meta.len() != *init_len
                || meta.modified().ok() != *init_mtime
                || &sha256_file(full).map_err(ExportError::Io)? != init_hash
            {
                return Err(ExportError::SourceChanged);
            }
        }

        let f = OpenOptions::new()
            .read(true)
            .write(true)
            .open(&temp_full)
            .map_err(ExportError::Io)?;
        f.sync_all().map_err(ExportError::Io)?;
        drop(f);

        let expected = {
            let mut staged = open_existing_file(output_root, &temp_rel_str).map_err(ExportError::Path)?;
            staged.fingerprint(cancel).map_err(map_staged_fingerprint)?
        };
        if target_full.exists() {
            return Err(ExportError::TargetAlreadyExists);
        }
        // Windows handle-based rename refuses a target created after validation.
        publish_prepared(output_root, &temp_rel_str, target_relative, &expected, cancel)
            .map_err(|error| match error {
                PublishError::Path(ExistingPathError::DestinationExists(_)) => ExportError::TargetAlreadyExists,
                PublishError::Path(error) => ExportError::Path(error),
                PublishError::Source(error) => map_staged_fingerprint(error),
            })?;
        drop(leases);

        Ok(ExportResult {
            output_path: target_relative.replace('\\', "/"),
            bytes: temp_meta.len(),
        })
    })();

    let _ = fs::remove_file(&temp_full);
    drop(stage_directories);
    let _ = fs::remove_dir(&stage_full);
    result
}

fn map_staged_fingerprint(error: FingerprintError) -> ExportError {
    match error {
        FingerprintError::Cancelled => ExportError::Process(ToolProcessError::Cancelled),
        FingerprintError::Conflict => ExportError::OutputInvalid("Geçici çıktı değişti; dosya yayımlanmadı.".into()),
        FingerprintError::Io(error) => ExportError::Io(error),
    }
}

pub fn extract_track(
    tool_dir: &Path,
    root: &Path,
    relative: &str,
    track_id: u64,
    format_name: &str,
    target_relative: &str,
    cancel: &AtomicBool,
) -> Result<ExportResult, ExportError> {
    extract_track_to(tool_dir, root, relative, track_id, format_name, root, target_relative, cancel)
}

#[allow(clippy::too_many_arguments)]
pub fn extract_track_to(
    tool_dir: &Path,
    root: &Path,
    relative: &str,
    track_id: u64,
    format_name: &str,
    output_root: &Path,
    target_relative: &str,
    cancel: &AtomicBool,
) -> Result<ExportResult, ExportError> {
    let report =
        inspect_ffprobe(tool_dir, root, relative, cancel).map_err(ExportError::Inspection)?;

    let selected = report
        .tracks
        .iter()
        .find(|t| t.id == track_id)
        .ok_or(ExportError::TrackNotFound(track_id))?;

    let (suffix, codec_args, muxer) = format_spec(&selected.kind, format_name)
        .ok_or_else(|| ExportError::InvalidFormat(format_name.to_owned()))?;

    let is_sub = selected.kind == "subtitle" || selected.kind == "subtitles";
    if is_sub && format_name != "Özgün altyazı" && format_name != "Original" {
        let codec_lower = selected
            .codec
            .as_deref()
            .unwrap_or("")
            .to_ascii_lowercase();
        if !TEXT_SUBTITLES.contains(&codec_lower.as_str()) {
            return Err(ExportError::BitmapSubtitleRequiresOcr);
        }
    }

    let source_full = root.join(relative);
    let mut args = vec![
        "-i".to_owned(),
        source_full.to_string_lossy().into_owned(),
        "-map".to_owned(),
        format!("0:{track_id}"),
        "-map_chapters".to_owned(),
        "-1".to_owned(),
        "-map_metadata".to_owned(),
        "-1".to_owned(),
    ];
    for &c in codec_args {
        args.push(c.to_owned());
    }

    render_validated(
        tool_dir,
        root,
        output_root,
        &[relative.to_owned()],
        target_relative,
        suffix,
        &args,
        muxer,
        &[&selected.kind],
        cancel,
    )
}

pub fn merge_tracks(
    tool_dir: &Path,
    root: &Path,
    selections: &[MergeSelection],
    target_relative: &str,
    cancel: &AtomicBool,
) -> Result<ExportResult, ExportError> {
    if selections.is_empty() {
        return Err(ExportError::InvalidFormat(
            "Birleştirilecek en az bir parça seçin.".into(),
        ));
    }

    let mut unique_sources: Vec<String> = Vec::new();
    let mut seen_pairs: HashSet<(String, u64)> = HashSet::new();
    let mut maps: Vec<String> = Vec::new();
    let mut expected_kinds: Vec<&'static str> = Vec::new();

    for sel in selections {
        let norm_rel = sel.relative.replace('\\', "/").to_lowercase();
        if !seen_pairs.insert((norm_rel.clone(), sel.track_id)) {
            return Err(ExportError::DuplicateSelection);
        }
        let src_index = if let Some(pos) = unique_sources
            .iter()
            .position(|s| s.replace('\\', "/").to_lowercase() == norm_rel)
        {
            pos
        } else {
            unique_sources.push(sel.relative.clone());
            unique_sources.len() - 1
        };

        let report = inspect_ffprobe(tool_dir, root, &sel.relative, cancel)
            .map_err(ExportError::Inspection)?;
        let selected = report
            .tracks
            .iter()
            .find(|t| t.id == sel.track_id)
            .ok_or(ExportError::TrackNotFound(sel.track_id))?;
        let kind = canonical_stream_kind(&selected.kind).ok_or_else(|| {
            ExportError::InvalidFormat(
                "Yalnız ses, görüntü ve altyazı parçaları birleştirilebilir.".into(),
            )
        })?;
        maps.push("-map".to_owned());
        maps.push(format!("{src_index}:{}", sel.track_id));
        expected_kinds.push(kind);
    }

    let mut args = Vec::new();
    for src in &unique_sources {
        args.push("-i".to_owned());
        args.push(root.join(src).to_string_lossy().into_owned());
    }
    args.extend(maps);
    args.extend([
        "-map_metadata".to_owned(),
        "0".to_owned(),
        "-map_chapters".to_owned(),
        "0".to_owned(),
        "-c".to_owned(),
        "copy".to_owned(),
    ]);

    render_validated(
        tool_dir,
        root,
        root,
        &unique_sources,
        target_relative,
        "mkv",
        &args,
        "matroska",
        &expected_kinds,
        cancel,
    )
}

#[allow(clippy::too_many_arguments)]
pub fn clip_video(
    tool_dir: &Path,
    root: &Path,
    relative: &str,
    start_ms: u64,
    end_ms: u64,
    format_name: &str,
    target_relative: &str,
    cancel: &AtomicBool,
) -> Result<ExportResult, ExportError> {
    if start_ms >= end_ms {
        return Err(ExportError::InvalidFormat(
            "Bitiş zamanı başlangıçtan sonra olmalı.".into(),
        ));
    }

    let (suffix, codec_args, muxer) = match format_name {
        "MP4" => (
            "mp4",
            &[
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac",
            ][..],
            "mp4",
        ),
        "MKV" => (
            "mkv",
            &[
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac",
            ][..],
            "matroska",
        ),
        "WebM" => (
            "webm",
            &[
                "-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-c:a", "libopus",
            ][..],
            "webm",
        ),
        _ => return Err(ExportError::InvalidFormat(format_name.to_owned())),
    };

    let report =
        inspect_ffprobe(tool_dir, root, relative, cancel).map_err(ExportError::Inspection)?;
    let duration_sec = report
        .raw
        .get("format")
        .and_then(|f| f.get("duration"))
        .and_then(|d| {
            d.as_str()
                .and_then(|s| s.parse::<f64>().ok())
                .or_else(|| d.as_f64())
        })
        .ok_or_else(|| ExportError::InvalidFormat("Video süresi doğrulanamadı.".into()))?;
    if !duration_sec.is_finite() || duration_sec <= 0.0 {
        return Err(ExportError::InvalidFormat("Geçersiz video süresi.".into()));
    }
    let duration_ms = duration_sec * 1000.0;
    if (end_ms as f64) > duration_ms + 0.5 {
        return Err(ExportError::InvalidFormat(
            "Bitiş zamanı videonun süresini aşıyor.".into(),
        ));
    }

    let has_video = report.tracks.iter().any(|t| t.kind == "video");
    if !has_video {
        return Err(ExportError::InvalidFormat(
            "Kesit almak için görüntü içeren bir dosya seçin.".into(),
        ));
    }
    let has_audio = report.tracks.iter().any(|t| t.kind == "audio");

    let start_str = format!("{:.3}", start_ms as f64 / 1000.0);
    let dur_str = format!("{:.3}", (end_ms - start_ms) as f64 / 1000.0);
    let source_full = root.join(relative);

    let mut args = vec![
        "-ss".to_owned(),
        start_str,
        "-i".to_owned(),
        source_full.to_string_lossy().into_owned(),
        "-t".to_owned(),
        dur_str,
        "-map".to_owned(),
        "0:v:0".to_owned(),
        "-map".to_owned(),
        "0:a:0?".to_owned(),
        "-sn".to_owned(),
        "-dn".to_owned(),
        "-map_metadata".to_owned(),
        "-1".to_owned(),
    ];
    for &c in codec_args {
        args.push(c.to_owned());
    }

    let mut expected = vec!["video"];
    if has_audio {
        expected.push("audio");
    }

    render_validated(
        tool_dir,
        root,
        root,
        &[relative.to_owned()],
        target_relative,
        suffix,
        &args,
        muxer,
        &expected,
        cancel,
    )
}
