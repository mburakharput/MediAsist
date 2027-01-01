#![cfg_attr(test, allow(dead_code))]

use crate::{
    contracts::{AppError, ErrorCode},
    file_safety::open_existing_file,
    media::remux::sha256_bytes,
    subtitle::{
        Cue, DualEditorSaveColumn, OffsetSuggestion, QualityFinding, Waveform,
        ReviewRecord, SubtitleMatch, TimebaseWarning, TranslationCandidate,
        affine_cues, analyze_season, compare_subtitles, detect_constant_offset,
        detect_timebase_warnings, diagnose_issues, export_subtitle_copy,
        find_missing_translation_candidates, fps_convert,
        line_wrap, mark_candidates_uncertain, merge_review_records, parse_srt_bytes,
        parse_srt_bytes_lenient, parse_sub,
        quality_findings, replace_text, save_dual_editors, save_srt_versioned,
        suggest_overlap_fixes, two_points_sync,
    },
};
#[cfg(debug_assertions)]
use crate::{
    commands::media::DevelopmentMedia,
    media::MediaTool,
    subtitle::{AssExportOptions, extract_waveform},
};
use std::{
    collections::BTreeMap,
    fs,
    path::{Path, PathBuf},
};
use std::sync::atomic::AtomicBool;
use tauri::State;
#[cfg(not(debug_assertions))]
use std::{io::Read, sync::{Arc, Mutex, atomic::{AtomicU32, Ordering}}};

#[cfg(debug_assertions)]
pub struct DevelopmentSubtitles {
    pub root: Option<PathBuf>,
}

#[cfg(debug_assertions)]
impl DevelopmentSubtitles {
    pub fn from_environment() -> Self {
        let root = std::env::var_os("MEDIASIST_DEV_MEDIA_ROOT")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute());
        Self { root }
    }
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SubtitleDocumentDto {
    pub relative: String,
    pub format: String,
    pub encoding: String,
    pub fps: Option<String>,
    pub sha256: String,
    pub cues: Vec<Cue>,
    pub issues: BTreeMap<usize, Vec<String>>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(tag = "kind", rename_all = "camelCase", rename_all_fields = "camelCase")]
pub enum SubtitleTransformRequest {
    LineWrap {
        width: usize,
        indices: Option<Vec<usize>>,
    },
    Replace {
        search: String,
        replacement: String,
        #[serde(alias = "case_sensitive")]
        case_sensitive: bool,
        #[serde(alias = "whole_word")]
        whole_word: bool,
        indices: Option<Vec<usize>>,
    },
    TwoPoints {
        #[serde(alias = "source_first")]
        source_first: i64,
        #[serde(alias = "target_first")]
        target_first: i64,
        #[serde(alias = "source_last")]
        source_last: i64,
        #[serde(alias = "target_last")]
        target_last: i64,
    },
    Shift {
        offset_ms: i64,
    },
    FpsConvert {
        #[serde(alias = "source_fps")]
        source_fps: String,
        #[serde(alias = "target_fps")]
        target_fps: String,
    },
}

#[cfg(test)]
#[test]
fn subtitle_transform_wire_format_accepts_react_and_legacy_field_names() {
    let cues = vec![Cue { start: 1000, end: 2000, text: "Merhaba".into() }];
    let shift = serde_json::from_str(r#"{"kind":"shift","offsetMs":500}"#).unwrap();
    assert_eq!(transform_development_cues(cues.clone(), shift).unwrap()[0].start, 1500);
    let align = serde_json::from_str(
        r#"{"kind":"twoPoints","sourceFirst":1000,"targetFirst":1500,"sourceLast":2000,"targetLast":3000}"#,
    ).unwrap();
    assert_eq!(transform_development_cues(cues, align).unwrap()[0].end, 3000);
    assert!(serde_json::from_str::<SubtitleTransformRequest>(
        r#"{"kind":"fpsConvert","source_fps":"24","target_fps":"25"}"#,
    ).is_ok());
    assert!(serde_json::from_str::<SubtitleTransformRequest>(
        r#"{"kind":"replace","search":"a","replacement":"b","caseSensitive":true,"wholeWord":false}"#,
    ).is_ok());
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct OverlapSuggestionDto {
    pub proposed: Vec<Cue>,
    pub remaining: Vec<(usize, usize)>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SubtitleComparisonSummaryDto {
    pub matches: Vec<SubtitleMatch>,
    pub missing_candidates: Vec<TranslationCandidate>,
    pub offset_suggestion: Option<OffsetSuggestion>,
    pub timebase_warnings: Vec<TimebaseWarning>,
    pub target_quality: Vec<QualityFinding>,
    pub merged_review: Vec<ReviewRecord>,
}

#[cfg(any(debug_assertions, test))]
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct DualSaveColumnRequest {
    pub relative: String,
    pub expected_sha256: String,
    pub cues: Vec<Cue>,
    pub is_working_copy: Option<bool>,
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

#[cfg(debug_assertions)]
#[tauri::command]
pub fn open_development_subtitle(
    relative: String,
    fps: Option<String>,
    state: State<'_, DevelopmentSubtitles>,
) -> Result<SubtitleDocumentDto, AppError> {
    let root = state
        .root
        .as_ref()
        .ok_or_else(|| err_invalid("Altyazı klasörü yapılandırılmadı."))?;
    read_subtitle(root, relative, fps)
}

fn read_subtitle(root: &Path, relative: String, fps: Option<String>) -> Result<SubtitleDocumentDto, AppError> {
    let _lease = open_existing_file(root, &relative)
        .map_err(|_| err_invalid("Geçerli bir yerel altyazı dosyası seçin."))?;
    let full = root.join(&relative);
    let ext = Path::new(&relative)
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();

    let raw = fs::read(&full).map_err(|e| err_io(&format!("Dosya okunamadı: {e}")))?;
    let sha256 = sha256_bytes(&raw);

    if ext == "sub" {
        let (cues, info) =
            parse_sub(&full, fps.as_deref()).map_err(|e| err_invalid(e.message()))?;
        let issues = diagnose_issues(&cues);
        Ok(SubtitleDocumentDto {
            relative: relative.replace('\\', "/"),
            format: info.format,
            encoding: "utf-8-sig".to_owned(),
            fps: info.fps,
            sha256,
            cues,
            issues,
        })
    } else if ext == "srt" {
        let (cues, enc) = parse_srt_bytes_lenient(&raw).map_err(|m| err_invalid(&m))?;
        let issues = diagnose_issues(&cues);
        Ok(SubtitleDocumentDto {
            relative: relative.replace('\\', "/"),
            format: "SRT".to_owned(),
            encoding: enc.label().to_owned(),
            fps: None,
            sha256,
            cues,
            issues,
        })
    } else {
        Err(err_invalid(
            "Yalnız .srt ve metin .sub altyazıları desteklenir.",
        ))
    }
}

#[tauri::command]
pub fn transform_development_cues(
    cues: Vec<Cue>,
    transform: SubtitleTransformRequest,
) -> Result<Vec<Cue>, AppError> {
    match transform {
        SubtitleTransformRequest::LineWrap { width, indices } => {
            line_wrap(&cues, width, indices.as_deref()).map_err(|m| err_invalid(&m))
        }
        SubtitleTransformRequest::Replace {
            search,
            replacement,
            case_sensitive,
            whole_word,
            indices,
        } => replace_text(
            &cues,
            &search,
            &replacement,
            case_sensitive,
            whole_word,
            indices.as_deref(),
        )
        .map_err(|m| err_invalid(&m)),
        SubtitleTransformRequest::TwoPoints {
            source_first,
            target_first,
            source_last,
            target_last,
        } => two_points_sync(&cues, source_first, target_first, source_last, target_last)
            .map_err(|m| err_invalid(&m)),
        SubtitleTransformRequest::Shift { offset_ms } => {
            affine_cues(&cues, 1, 1, offset_ms).map_err(|message| err_invalid(&message))
        }
        SubtitleTransformRequest::FpsConvert {
            source_fps,
            target_fps,
        } => fps_convert(&cues, &source_fps, &target_fps).map_err(|m| err_invalid(&m)),
    }
}

#[tauri::command]
pub fn suggest_development_overlaps(cues: Vec<Cue>) -> Result<OverlapSuggestionDto, AppError> {
    let (proposed, remaining) =
        suggest_overlap_fixes(&cues, 10, 300).map_err(|m| err_invalid(&m))?;
    Ok(OverlapSuggestionDto {
        proposed,
        remaining,
    })
}

#[tauri::command]
pub async fn inspect_subtitle_quality(cues: Vec<Cue>) -> Result<Vec<QualityFinding>, AppError> {
    tauri::async_runtime::spawn_blocking(move || {
        quality_findings(&cues).map_err(|message| err_invalid(&message))
    })
    .await
    .map_err(|_| err_io("Altyazı kalite denetimi tamamlanamadı."))?
}

#[tauri::command]
pub fn compare_development_subtitles(
    source_cues: Vec<Cue>,
    target_cues: Vec<Cue>,
    offset_ms: Option<i64>,
    scale: Option<f64>,
) -> Result<SubtitleComparisonSummaryDto, AppError> {
    let off = offset_ms.unwrap_or(0);
    let sc = scale.unwrap_or(1.0);
    let matches = compare_subtitles(&source_cues, &target_cues, off, sc, 0.35, 4, &[])
        .map_err(|m| err_invalid(&m))?;
    let raw_candidates =
        find_missing_translation_candidates(&matches, 500, true).map_err(|m| err_invalid(&m))?;
    let offset_suggestion =
        detect_constant_offset(&source_cues, &target_cues, sc, off).map_err(|m| err_invalid(&m))?;
    let timebase_warnings = detect_timebase_warnings(&source_cues, &target_cues, sc, off)
        .map_err(|m| err_invalid(&m))?;
    let missing_candidates = mark_candidates_uncertain(
        &raw_candidates,
        offset_suggestion.is_some(),
        !timebase_warnings.is_empty(),
    );
    let target_quality = quality_findings(&target_cues).map_err(|m| err_invalid(&m))?;
    let merged_review = merge_review_records(&missing_candidates, &[], &target_quality, &[], 500)
        .map_err(|m| err_invalid(&m))?;

    Ok(SubtitleComparisonSummaryDto {
        matches,
        missing_candidates,
        offset_suggestion,
        timebase_warnings,
        target_quality,
        merged_review,
    })
}

#[cfg(debug_assertions)]
#[tauri::command]
pub async fn audit_development_season(
    subfolder: Option<String>,
    state: State<'_, DevelopmentSubtitles>,
) -> Result<serde_json::Value, AppError> {
    let root = state
        .root
        .clone()
        .ok_or_else(|| err_invalid("Altyazı klasörü yapılandırılmadı."))?;
    let target = match subfolder.as_deref().map(str::trim).filter(|s| !s.is_empty()) {
        Some(rel) => {
            if Path::new(rel).is_absolute()
                || Path::new(rel)
                    .components()
                    .any(|c| matches!(c, std::path::Component::ParentDir))
            {
                return Err(err_invalid("Geçersiz sezon alt klasörü."));
            }
            root.join(rel)
        }
        None => root,
    };
    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        analyze_season(&target, &cancel).map_err(|m| err_invalid(&m))
    })
    .await
    .map_err(|_| err_io("Sezon denetimi yarıda kesildi."))?
}

#[cfg(debug_assertions)]
#[tauri::command]
pub async fn extract_development_waveform(
    video_relative: String,
    max_bins: Option<usize>,
    sub_state: State<'_, DevelopmentSubtitles>,
    media_state: State<'_, DevelopmentMedia>,
) -> Result<Waveform, AppError> {
    let root = sub_state
        .root
        .clone()
        .ok_or_else(|| err_invalid("Medya/altyazı klasörü yapılandırılmadı."))?;
    let tool_folder = media_state
        .find_tool_folder(MediaTool::Ffmpeg)
        .ok_or_else(|| err_invalid("Dalga formu için FFmpeg ve FFprobe gerekli."))?;
    let bins = max_bins.unwrap_or(1000);
    tauri::async_runtime::spawn_blocking(move || {
        let cancel = AtomicBool::new(false);
        extract_waveform(&tool_folder, &root, &video_relative, bins, &cancel)
            .map_err(|m| err_io(&m))
    })
    .await
    .map_err(|_| err_io("Dalga formu analizi yarıda kesildi."))?
}

#[cfg(debug_assertions)]
#[tauri::command]
pub fn save_development_dual_subtitles(
    columns: Vec<DualSaveColumnRequest>,
    state: State<'_, DevelopmentSubtitles>,
) -> Result<Vec<String>, AppError> {
    let root = state
        .root
        .as_ref()
        .ok_or_else(|| err_invalid("Altyazı klasörü yapılandırılmadı."))?;
    let mut prepared = Vec::with_capacity(columns.len());
    for col in columns {
        let _lease = open_existing_file(root, &col.relative)
            .map_err(|_| err_invalid("Kaynak SRT dosyası bulunamadı."))?;
        let full = root.join(&col.relative);
        let disk_raw = fs::read(&full).map_err(|e| err_io(&format!("SRT okunamadı: {e}")))?;
        if !sha256_bytes(&disk_raw).eq_ignore_ascii_case(&col.expected_sha256) {
            return Err(err_invalid(&format!(
                "Altyazı dışarıdan değişmiş; hiçbir dosya kaydedilmedi: {}",
                col.relative
            )));
        }
        prepared.push(DualEditorSaveColumn {
            path: full,
            saved_raw: disk_raw,
            cues: col.cues,
            active_editor_override: None,
            is_working_copy: col.is_working_copy.unwrap_or(false),
        });
    }
    let outcomes = save_dual_editors(&prepared).map_err(|m| err_invalid(&m))?;
    Ok(outcomes
        .into_iter()
        .map(|o| sha256_bytes(&o.saved_raw))
        .collect())
}

#[cfg(debug_assertions)]
#[tauri::command]
pub fn save_development_subtitle_versioned(
    relative: String,
    expected_sha256: String,
    cues: Vec<Cue>,
    state: State<'_, DevelopmentSubtitles>,
) -> Result<String, AppError> {
    let root = state
        .root
        .as_ref()
        .ok_or_else(|| err_invalid("Altyazı klasörü yapılandırılmadı."))?;
    let _lease = open_existing_file(root, &relative)
        .map_err(|_| err_invalid("Kaynak altyazı bulunamadı."))?;
    let full = root.join(&relative);
    let raw = fs::read(&full).map_err(|e| err_io(&format!("Kaynak okunamadı: {e}")))?;
    if !sha256_bytes(&raw).eq_ignore_ascii_case(&expected_sha256) {
        return Err(err_invalid("Kaynak dosya değişti; yeniden açın."));
    }
    let saved = save_srt_versioned(&full, &raw, &cues).map_err(|m| err_invalid(&m))?;
    let rel_saved = saved
        .strip_prefix(root)
        .unwrap_or(&saved)
        .to_string_lossy()
        .replace('\\', "/");
    Ok(rel_saved)
}

#[cfg(debug_assertions)]
#[tauri::command]
pub fn export_development_subtitle(
    source_relative: String,
    target_relative: String,
    cues: Vec<Cue>,
    ass_options: Option<AssExportOptions>,
    indices: Option<Vec<usize>>,
    state: State<'_, DevelopmentSubtitles>,
) -> Result<String, AppError> {
    let root = state
        .root
        .as_ref()
        .ok_or_else(|| err_invalid("Altyazı klasörü yapılandırılmadı."))?;
    if target_relative.is_empty()
        || Path::new(&target_relative).is_absolute()
        || Path::new(&target_relative)
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        return Err(err_invalid("Geçersiz dışa aktarma yolu."));
    }
    let _lease = open_existing_file(root, &source_relative)
        .map_err(|_| err_invalid("Kaynak altyazı bulunamadı."))?;
    let src_full = root.join(&source_relative);
    let tgt_full = root.join(&target_relative);
    export_subtitle_copy(
        &src_full,
        &tgt_full,
        &cues,
        ass_options.as_ref(),
        indices.as_deref(),
    )
    .map_err(|m| err_invalid(&m))?;
    Ok(target_relative.replace('\\', "/"))
}

#[cfg(not(debug_assertions))]
#[derive(Clone, Debug)]
struct EmbeddedSubtitleOrigin {
    source_video: PathBuf,
    subtitle_ordinal: usize,
    lang: String,
    title: String,
    output_dir: Option<PathBuf>,
    source_archive: Option<PathBuf>,
}

#[cfg(not(debug_assertions))]
#[derive(Default)]
pub struct SelectedSubtitle {
    next_id: AtomicU32,
    selected: Arc<Mutex<SubtitleSelections>>,
    batch_files: Mutex<Vec<(String, PathBuf)>>,
    embedded_origins: Mutex<std::collections::HashMap<PathBuf, EmbeddedSubtitleOrigin>>,
    source_archives: Mutex<std::collections::HashMap<PathBuf, PathBuf>>,
    waveform_tools: Mutex<Option<PathBuf>>,
    recap_sources: Mutex<Option<RecapSelection>>,
}

#[cfg(not(debug_assertions))]
type SubtitleSelections = [Option<(u32, PathBuf)>; 2];

#[cfg(not(debug_assertions))]
fn verified_waveform_tools(folder: &Path) -> Result<Vec<crate::file_safety::OpenedFile>, AppError> {
    let missing = || err_invalid("Bu klasörde onaylı FFmpeg ve FFprobe sürümü bulunamadı.");
    let pins = crate::media::components::pinned_files("ffmpeg").ok_or_else(missing)?;
    let cancel = AtomicBool::new(false);
    ["ffmpeg.exe", "ffprobe.exe"].into_iter().map(|name| {
        let mut file = open_existing_file(folder, name).map_err(|_| missing())?;
        let hash = file.fingerprint(&cancel).map_err(|_| missing())?.sha256
            .iter().map(|byte| format!("{byte:02x}")).collect::<String>();
        if pins.get(name) != Some(&hash) {
            return Err(missing());
        }
        Ok(file)
    }).collect()
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn select_waveform_tools<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    state: State<'_, SelectedSubtitle>,
) -> Result<(), AppError> {
    let folder = crate::commands::folder_picker::pick_folder(window).await?;
    let folder = tauri::async_runtime::spawn_blocking(move || {
        let _tools = verified_waveform_tools(&folder)?;
        Ok::<_, AppError>(folder)
    }).await.map_err(|_| err_io("FFmpeg klasörü doğrulanamadı."))??;
    *state.waveform_tools.lock().map_err(|_| err_io("FFmpeg seçimi saklanamadı."))? = Some(folder);
    Ok(())
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn extract_selected_waveform<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    state: State<'_, SelectedSubtitle>,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
    preview_token: Option<String>,
    bins: Option<usize>,
    audio_ordinal: Option<usize>,
) -> Result<Waveform, AppError> {
        let tools = {
            let manual = state.waveform_tools.lock().map_err(|_| err_io("FFmpeg seçimi okunamadı."))?.clone();
            crate::video_preview::discover_verified_tool_folder("ffmpeg", manual.as_deref())
                .ok_or_else(|| err_invalid("Önce FFmpeg klasörünü seçin veya Bileşenler'den doğrulayın."))?
        };
    let media = match preview_token {
        Some(token) => preview_state.leased_source_path(&token)
            .ok_or_else(|| err_invalid("Önizleme videosu oturumu bulunamadı; videoyu yeniden seçin."))?,
        None => crate::commands::folder_picker::pick_file(window).await?,
    };
    tauri::async_runtime::spawn_blocking(move || {
        let (root, name) = selected_path(&media)?;
        let _tools = verified_waveform_tools(&tools)?;
        crate::subtitle::waveform::extract_waveform_for_audio(
            &tools, root, name, bins.unwrap_or(800), audio_ordinal.unwrap_or(0), &AtomicBool::new(false),
        )
            .map_err(|message| err_io(&message))
    }).await.map_err(|_| err_io("Ses dalga formu çıkarılamadı."))?
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub fn place_waveform_boundary(cue: Cue, boundary: String, time_ms: i64, duration_ms: i64) -> Result<Cue, AppError> {
    crate::subtitle::propose_boundary(&cue, &boundary, time_ms, duration_ms)
        .map_err(|message| err_invalid(&message))
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SelectedSubtitleDocument {
    selection_id: u32,
    document: SubtitleDocumentDto,
    #[serde(skip_serializing_if = "Option::is_none")]
    preview_video: Option<crate::video_preview::StudioVideoPreviewDto>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    available_files: Vec<String>,
    #[serde(default)]
    active_file_index: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    embedded_mkv_target: Option<String>,
}

#[cfg(not(debug_assertions))]
fn is_subtitle_ext(path: &Path) -> bool {
    path.extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| e.eq_ignore_ascii_case("srt") || e.eq_ignore_ascii_case("sub"))
}

#[cfg(not(debug_assertions))]
fn is_archive_ext(path: &Path) -> bool {
    path.extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| matches!(e.to_ascii_lowercase().as_str(), "zip" | "rar" | "7z"))
}

#[cfg(not(debug_assertions))]
fn collect_subtitles_in_dir_recursive(
    root: &Path,
    dir: &Path,
    out: &mut Vec<(String, PathBuf)>,
    depth: usize,
) {
    if depth > 6 {
        return;
    }
    let Ok(entries) = fs::read_dir(dir) else { return };
    for entry in entries.flatten() {
        let p = entry.path();
        if p.is_dir() {
            collect_subtitles_in_dir_recursive(root, &p, out, depth + 1);
        } else if p.is_file() && is_subtitle_ext(&p) {
            let label = p
                .strip_prefix(root)
                .ok()
                .map(|r| r.to_string_lossy().replace('\\', "/"))
                .filter(|s| !s.is_empty())
                .or_else(|| p.file_name().and_then(|n| n.to_str()).map(str::to_owned))
                .unwrap_or_else(|| "altyazi.srt".to_owned());
            out.push((label, p));
        }
    }
}

#[cfg(not(debug_assertions))]
fn extract_embedded_subtitles_from_video(
    video: &Path,
    output_dir: Option<PathBuf>,
    source_archive: Option<PathBuf>,
) -> Result<(Vec<(String, PathBuf)>, Vec<(PathBuf, EmbeddedSubtitleOrigin)>), AppError> {
    let ffmpeg_dir = crate::video_preview::discover_verified_tool_folder("ffmpeg", None)
        .ok_or_else(|| err_invalid("Medya dosyasındaki gömülü altyazıyı okumak için Bileşenler'den FFmpeg aracını doğrulayın."))?;
    let ffprobe = ffmpeg_dir.join("ffprobe.exe");
    let ffmpeg = ffmpeg_dir.join("ffmpeg.exe");
    if !ffprobe.is_file() || !ffmpeg.is_file() {
        return Err(err_invalid("Medya dosyasındaki gömülü altyazıyı okumak için FFmpeg ve FFprobe gerekli."));
    }

    let mut probe_cmd = std::process::Command::new(&ffprobe);
    probe_cmd
        .args([
            "-v",
            "error",
            "-select_streams",
            "s",
            "-show_entries",
            "stream=index,codec_name:stream_tags=language,title",
            "-of",
            "json",
        ])
        .arg(video);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        probe_cmd.creation_flags(0x0800_0000);
    }
    let output = probe_cmd
        .output()
        .map_err(|_| err_io("Medya dosyasındaki gömülü altyazı izleri okunamadı."))?;
    if !output.status.success() {
        return Err(err_invalid("Medya dosyasındaki altyazı izleri incelenemedi."));
    }

    let json: serde_json::Value = serde_json::from_slice(&output.stdout)
        .map_err(|_| err_invalid("FFprobe altyazı listesi çözümlenemedi."))?;
    let Some(streams) = json.get("streams").and_then(|s| s.as_array()) else {
        return Err(err_invalid("Seçilen medya dosyasında gömülü altyazı bulunamadı."));
    };

    let mut tracks: Vec<(u64, usize, String, String, u8)> = Vec::new();
    for (sub_ord, stream) in streams.iter().enumerate() {
        let Some(index) = stream.get("index").and_then(|v| v.as_u64()) else {
            continue;
        };
        let codec = stream
            .get("codec_name")
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        let is_text = matches!(
            codec.as_str(),
            "subrip" | "srt" | "ass" | "ssa" | "webvtt" | "mov_text" | "text" | "ttml" | "sami" | "microdvd" | "jacosub" | "realtext" | "stl"
        );
        if !is_text {
            continue;
        }
        let tags = stream.get("tags");
        let lang = tags
            .and_then(|t| t.get("language"))
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .trim()
            .to_ascii_lowercase();
        let title = tags
            .and_then(|t| t.get("title"))
            .and_then(|v| v.as_str())
            .unwrap_or("")
            .trim()
            .to_owned();
        let priority = match lang.as_str() {
            "tur" | "tr" => 0,
            "eng" | "en" => 1,
            _ => 2,
        };
        tracks.push((index, sub_ord, lang, title, priority));
    }

    if tracks.is_empty() {
        return Err(err_invalid("Seçilen medya dosyasında okunabilir gömülü metin altyazısı bulunamadı."));
    }
    tracks.sort_by_key(|(idx, _, _, _, prio)| (*prio, *idx));
    tracks.truncate(12);

    let stem = video
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("medya");
    let stamp = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_millis())
        .unwrap_or(0);
    let out_dir = std::env::temp_dir()
        .join("mediasist-embedded-subs")
        .join(format!("{}-{stamp}", std::process::id()));
    std::fs::create_dir_all(&out_dir)
        .map_err(|_| err_io("Gömülü altyazı için geçici klasör oluşturulamadı."))?;

    let mut extracted: Vec<(String, PathBuf)> = Vec::new();
    let mut origins: Vec<(PathBuf, EmbeddedSubtitleOrigin)> = Vec::new();
    for (order, (stream_index, sub_ord, lang, title, _)) in tracks.into_iter().enumerate() {
        let mut tag_parts: Vec<String> = Vec::new();
        if !lang.is_empty() {
            tag_parts.push(lang.clone());
        }
        if !title.is_empty() {
            tag_parts.push(title.clone());
        }
        let suffix = if tag_parts.is_empty() {
            format!("Gömülü #{}", order + 1)
        } else {
            format!("Gömülü · {}", tag_parts.join(" · "))
        };
        let label = format!("{stem} [{suffix}].srt");
        let safe_file = format!("track_{}_{}.srt", order + 1, stream_index);
        let out_path = out_dir.join(safe_file);

        let mut cmd = std::process::Command::new(&ffmpeg);
        cmd.args(["-nostdin", "-y", "-v", "error", "-i"])
            .arg(video)
            .args(["-map", &format!("0:{stream_index}"), "-c:s", "srt"])
            .arg(&out_path);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000);
        }
        if let Ok(st) = cmd.status()
            && st.success()
            && out_path.is_file()
            && std::fs::metadata(&out_path).is_ok_and(|m| m.len() > 0)
        {
            origins.push((
                out_path.clone(),
                EmbeddedSubtitleOrigin {
                    source_video: video.to_path_buf(),
                    subtitle_ordinal: sub_ord,
                    lang,
                    title,
                    output_dir: output_dir.clone(),
                    source_archive: source_archive.clone(),
                },
            ));
            extracted.push((label, out_path));
        }
    }

    if extracted.is_empty() {
        return Err(err_invalid("Medya dosyasındaki gömülü altyazı dışa aktarılamadı."));
    }
    Ok((extracted, origins))
}

#[cfg(not(debug_assertions))]
fn collect_subtitle_sources_from_paths<R: tauri::Runtime>(
    app: &tauri::AppHandle<R>,
    paths: &[PathBuf],
    rar_tools: Option<&Path>,
) -> Result<(Vec<(String, PathBuf)>, Option<PathBuf>, Vec<(PathBuf, EmbeddedSubtitleOrigin)>, Vec<(PathBuf, PathBuf)>), AppError> {
    let mut subs: Vec<(String, PathBuf)> = Vec::new();
    let mut video: Option<PathBuf> = None;
    let mut archive_output_dir: Option<PathBuf> = None;
    let mut source_archive_path: Option<PathBuf> = None;
    let mut extracted_archive_map: Vec<(PathBuf, PathBuf)> = Vec::new();

    let extract_archive = |arch: &Path| -> Result<PathBuf, AppError> {
        let ext = arch
            .extension()
            .and_then(|e| e.to_str())
            .map(|e| e.to_ascii_lowercase())
            .unwrap_or_default();
        if ext == "zip" {
            crate::commands::archive::import_zip_at(app, arch)
                .map(|i| i.folder)
                .or_else(|e| {
                    if let Some(tools) = rar_tools {
                        crate::commands::archive::import_rar_at(app, arch, tools).map(|i| i.folder)
                    } else {
                        Err(e)
                    }
                })
        } else if let Some(tools) = rar_tools {
            crate::commands::archive::import_rar_at(app, arch, tools).map(|i| i.folder)
        } else {
            Err(err_invalid("RAR/7Z arşivini açmak için Bileşenler'den 7-Zip aracını doğrulayın."))
        }
    };

    let is_single_zip = paths.len() == 1
        && paths[0].extension().and_then(|e| e.to_str()).is_some_and(|e| e.eq_ignore_ascii_case("zip"));
    let rar_first = if is_single_zip {
        None
    } else {
        crate::archive::media_rar::resolve_dropped_rar_paths(paths)
    };

    if let Some(first) = rar_first {
        let extracted = extract_archive(&first)?;
        collect_subtitles_in_dir_recursive(&extracted, &extracted, &mut subs, 0);
        for (_, sub_path) in &subs {
            extracted_archive_map.push((sub_path.clone(), first.clone()));
        }
        if let Ok(inv) = crate::archive::inventory(&extracted, &AtomicBool::new(false)) {
            video = inv.entries.into_iter().map(|e| extracted.join(&e.relative)).find(|p| is_video_ext(p));
            if video.is_some() {
                archive_output_dir = first.parent().map(Path::to_path_buf);
                source_archive_path = Some(first.clone());
            }
        }
    } else {
        for p in paths {
            if p.is_dir() {
                collect_subtitles_in_dir_recursive(p, p, &mut subs, 0);
                if video.is_none()
                    && let Ok(inv) = crate::archive::inventory(p, &AtomicBool::new(false))
                {
                    video = inv.entries.into_iter().map(|e| p.join(&e.relative)).find(|v| is_video_ext(v));
                }
            } else if p.is_file() && is_archive_ext(p) {
                let extracted = extract_archive(p)?;
                let mut arch_subs = Vec::new();
                collect_subtitles_in_dir_recursive(&extracted, &extracted, &mut arch_subs, 0);
                for (_, sub_path) in &arch_subs {
                    extracted_archive_map.push((sub_path.clone(), p.clone()));
                }
                subs.extend(arch_subs);
                if video.is_none()
                    && let Ok(inv) = crate::archive::inventory(&extracted, &AtomicBool::new(false))
                {
                    video = inv.entries.into_iter().map(|e| extracted.join(&e.relative)).find(|v| is_video_ext(v));
                    if video.is_some() {
                        archive_output_dir = p.parent().map(Path::to_path_buf);
                        source_archive_path = Some(p.clone());
                    }
                }
            } else if p.is_file() && is_subtitle_ext(p) {
                let label = p
                    .file_name()
                    .and_then(|n| n.to_str())
                    .unwrap_or("altyazi.srt")
                    .to_owned();
                subs.push((label, p.clone()));
            } else if p.is_file() && is_video_ext(p) && video.is_none() {
                video = Some(p.clone());
            }
        }
    }

    subs.sort_by(|a, b| a.0.to_ascii_lowercase().cmp(&b.0.to_ascii_lowercase()));
    let mut seen_paths = std::collections::HashSet::new();
    subs.retain(|(_, p)| seen_paths.insert(p.clone()));
    let mut embedded_origins = Vec::new();
    if subs.is_empty() {
        if let Some(ref video_path) = video {
            let (extracted, origins) = extract_embedded_subtitles_from_video(video_path, archive_output_dir, source_archive_path)?;
            subs = extracted;
            embedded_origins = origins;
        } else {
            return Err(err_invalid("Seçilen kaynakta SRT/SUB altyazı dosyası bulunamadı."));
        }
    }
    Ok((subs, video, embedded_origins, extracted_archive_map))
}

#[cfg(not(debug_assertions))]
fn is_video_ext(path: &Path) -> bool {
    path.extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| matches!(
            e.to_ascii_lowercase().as_str(),
            "mkv" | "mp4" | "avi" | "mov" | "m4v" | "webm" | "ts" | "wmv"
        ))
}

#[cfg(not(debug_assertions))]
async fn prepare_optional_preview(
    preview_state: &crate::video_preview::StudioVideoPreviewState,
    video_path: Option<PathBuf>,
) -> Option<crate::video_preview::StudioVideoPreviewDto> {
    let video = video_path?;
    let ptr = preview_state as *const crate::video_preview::StudioVideoPreviewState as usize;
    tauri::async_runtime::spawn_blocking(move || {
        let st = unsafe { &*(ptr as *const crate::video_preview::StudioVideoPreviewState) };
        crate::video_preview::prepare_video_preview(st, &video, None).ok()
    })
    .await
    .ok()
    .flatten()
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn open_selected_subtitle<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    window: tauri::WebviewWindow<R>,
    state: State<'_, SelectedSubtitle>,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
    rar_state: State<'_, crate::commands::archive::ReleaseRarTools>,
    fps: Option<String>,
    secondary: Option<bool>,
) -> Result<SelectedSubtitleDocument, AppError> {
    let is_secondary = secondary.unwrap_or(false);
    if is_secondary {
        let selected = crate::commands::folder_picker::pick_file(window).await?;
        return open_subtitle_selection(selected, &state, fps, true, Vec::new(), 0).await;
    }
    let picked = crate::commands::folder_picker::pick_files(window, 100).await?;
    let rar_tools = crate::commands::archive::rar_tools(&rar_state).ok();
    let app_clone = app.clone();
    let (subs, video_path, embedded_origins, extracted_archive_map) = tauri::async_runtime::spawn_blocking(move || {
        collect_subtitle_sources_from_paths(&app_clone, &picked, rar_tools.as_deref())
    })
    .await
    .map_err(|_| err_invalid("Seçilen altyazı kaynağı açılamadı."))??;

    let available_files: Vec<String> = subs.iter().map(|(label, _)| label.clone()).collect();
    let first_path = subs[0].1.clone();
    if let Ok(mut guard) = state.batch_files.lock() {
        *guard = subs;
    }
    if let Ok(mut map) = state.embedded_origins.lock() {
        for (p, origin) in embedded_origins {
            map.insert(p, origin);
        }
    }
    if let Ok(mut arch_map) = state.source_archives.lock() {
        for (sub_path, arch_path) in extracted_archive_map {
            arch_map.insert(sub_path, arch_path);
        }
    }
    let mut opened = open_subtitle_selection(first_path, &state, fps, false, available_files, 0).await?;
    opened.preview_video = prepare_optional_preview(preview_state.inner(), video_path).await;
    Ok(opened)
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn open_dropped_subtitle<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, SelectedSubtitle>,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
    dropped: State<'_, crate::commands::archive::ArchiveDropState>,
    rar_state: State<'_, crate::commands::archive::ReleaseRarTools>,
    id: u32,
    fps: Option<String>,
) -> Result<SelectedSubtitleDocument, AppError> {
    let files = dropped.take(id).ok_or_else(|| err_invalid("Dosya seçiminin süresi doldu. Yeniden bırakın."))?;
    let rar_tools = crate::commands::archive::rar_tools(&rar_state).ok();
    let app_clone = app.clone();
    let (subs, video_path, embedded_origins, extracted_archive_map) = tauri::async_runtime::spawn_blocking(move || {
        collect_subtitle_sources_from_paths(&app_clone, &files, rar_tools.as_deref())
    })
    .await
    .map_err(|_| err_invalid("Bırakılan altyazı kaynağı açılamadı."))??;

    let available_files: Vec<String> = subs.iter().map(|(label, _)| label.clone()).collect();
    let first_path = subs[0].1.clone();
    if let Ok(mut guard) = state.batch_files.lock() {
        *guard = subs;
    }
    if let Ok(mut map) = state.embedded_origins.lock() {
        for (p, origin) in embedded_origins {
            map.insert(p, origin);
        }
    }
    if let Ok(mut arch_map) = state.source_archives.lock() {
        for (sub_path, arch_path) in extracted_archive_map {
            arch_map.insert(sub_path, arch_path);
        }
    }
    let mut opened = open_subtitle_selection(first_path, &state, fps, false, available_files, 0).await?;
    opened.preview_video = prepare_optional_preview(preview_state.inner(), video_path).await;
    Ok(opened)
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn switch_selected_subtitle_batch_item(
    state: State<'_, SelectedSubtitle>,
    index: usize,
    fps: Option<String>,
) -> Result<SelectedSubtitleDocument, AppError> {
    let (target_path, available_files) = {
        let guard = state.batch_files.lock().map_err(|_| err_io("Altyazı listesi okunamadı."))?;
        let (_, path) = guard
            .get(index)
            .ok_or_else(|| err_invalid("Seçilen altyazı dosyası listede bulunamadı."))?;
        let labels = guard.iter().map(|(label, _)| label.clone()).collect::<Vec<_>>();
        (path.clone(), labels)
    };
    open_subtitle_selection(target_path, &state, fps, false, available_files, index).await
}

#[cfg(not(debug_assertions))]
async fn open_subtitle_selection(
    selected: PathBuf,
    state: &SelectedSubtitle,
    fps: Option<String>,
    secondary: bool,
    available_files: Vec<String>,
    active_file_index: usize,
) -> Result<SelectedSubtitleDocument, AppError> {
    let doc = read_selected_subtitle(selected.clone(), fps).await?;
    let embedded_mkv_target = state
        .embedded_origins
        .lock()
        .ok()
        .and_then(|map| map.get(&selected).cloned())
        .and_then(|o| o.source_video.file_name().and_then(|n| n.to_str()).map(str::to_owned));
    let mut stored = state.selected.lock().map_err(|_| err_io("Dosya seçimi saklanamadı."))?;
    let selection_id = state.next_id.fetch_add(1, Ordering::Relaxed);
    let slot = usize::from(secondary);
    stored[slot] = Some((selection_id, selected));
    if slot == 0 {
        stored[1] = None;
    }
    Ok(SelectedSubtitleDocument {
        selection_id,
        document: doc,
        preview_video: None,
        available_files,
        active_file_index,
        embedded_mkv_target,
    })
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct EmbedStudioMkvResult {
    output_path: String,
    replaced_in_place: bool,
    sha256: String,
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn embed_studio_subtitle_to_mkv<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    selection_id: u32,
    cues: Vec<Cue>,
    state: State<'_, SelectedSubtitle>,
    native_player: State<'_, crate::native_player::NativeVideoPlayerState>,
) -> Result<EmbedStudioMkvResult, AppError> {
    let (delete_source_archives, archive_cleanup_mode) = {
        use tauri::Manager;
        app.path()
            .app_local_data_dir()
            .ok()
            .map(|d| crate::settings::read_archive_cleanup_prefs(&d))
            .unwrap_or((true, "permanent".to_owned()))
    };
    let selected_path = {
        let guard = state.selected.lock().map_err(|_| err_io("Dosya seçimi okunamadı."))?;
        guard
            .iter()
            .flatten()
            .find(|(id, _)| *id == selection_id)
            .map(|(_, path)| path.clone())
            .ok_or_else(|| err_invalid("Seçili altyazı oturumu bulunamadı."))?
    };
    let origin = {
        let map = state.embedded_origins.lock().map_err(|_| err_io("Gömülü altyazı kaynağı okunamadı."))?;
        map.get(&selected_path)
            .cloned()
            .ok_or_else(|| err_invalid("Bu altyazı bir medya dosyasından gömülü olarak açılmadı."))?
    };
    if origin.output_dir.is_none() {
        // Release any active libvlc file lock before replacing the source MKV in place.
        let _ = native_player.close();
    }
    tauri::async_runtime::spawn_blocking(move || {
        use sha2::{Digest, Sha256};

        let mkv_dir = crate::video_preview::discover_verified_tool_folder("mkvtoolnix", None)
            .ok_or_else(|| err_invalid("MKV içine gömmek için Bileşenler'den MKVToolNix aracını doğrulayın."))?;
        let mkvmerge = mkv_dir.join("mkvmerge.exe");
        if !mkvmerge.is_file() {
            return Err(err_invalid("mkvmerge.exe bulunamadı."));
        }
        if !origin.source_video.is_file() {
            return Err(err_invalid("Kaynak medya dosyası artık bulunamıyor."));
        }

        // 1. Write edited cues as UTF-8 SRT to the extracted temp path.
        let srt_text = crate::subtitle::render_srt_text(&cues, "\r\n")
            .map_err(|message| err_invalid(&message))?;
        let srt_bytes = srt_text.as_bytes();
        std::fs::write(&selected_path, srt_bytes)
            .map_err(|_| err_io("Düzenlenen altyazı geçici dosyaya yazılamadı."))?;
        let sha256: String = Sha256::digest(srt_bytes)
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect();

        // 2. Inspect source MKV to find the exact subtitle track ID to replace.
        let mut probe_cmd = std::process::Command::new(&mkvmerge);
        probe_cmd.args(["-J"]).arg(&origin.source_video);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            probe_cmd.creation_flags(0x0800_0000);
        }
        let probe_out = probe_cmd.output().map_err(|_| err_io("MKV izleri incelenemedi."))?;
        let probe_json: serde_json::Value = serde_json::from_slice(&probe_out.stdout)
            .map_err(|_| err_invalid("MKV iz listesi çözümlenemedi."))?;
        let sub_ids: Vec<u64> = probe_json
            .get("tracks")
            .and_then(|t| t.as_array())
            .into_iter()
            .flatten()
            .filter(|t| t.get("type").and_then(|v| v.as_str()) == Some("subtitles"))
            .filter_map(|t| t.get("id").and_then(|v| v.as_u64()))
            .collect();
        let replace_id = sub_ids.get(origin.subtitle_ordinal).copied();
        let keep_sub_ids: Vec<String> = sub_ids
            .iter()
            .copied()
            .filter(|id| Some(*id) != replace_id)
            .map(|id| id.to_string())
            .collect();

        // 3. Remux into a temporary MKV alongside destination.
        let stem = origin
            .source_video
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("medya");
        let dest_dir = origin
            .output_dir
            .clone()
            .or_else(|| origin.source_video.parent().map(Path::to_path_buf))
            .ok_or_else(|| err_io("Hedef klasör belirlenemedi."))?;
        let stamp = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_millis())
            .unwrap_or(0);
        let temp_mkv = dest_dir.join(format!(".{stem}.{stamp}.embed.tmp.mkv"));

        let mut merge_cmd = std::process::Command::new(&mkvmerge);
        merge_cmd.arg("-o").arg(&temp_mkv);
        if keep_sub_ids.is_empty() {
            merge_cmd.arg("--no-subtitles");
        } else {
            merge_cmd.arg("--subtitle-tracks").arg(keep_sub_ids.join(","));
        }
        merge_cmd.arg(&origin.source_video);
        let lang = if origin.lang.len() == 3 {
            origin.lang.as_str()
        } else if origin.lang == "tr" {
            "tur"
        } else if origin.lang == "en" {
            "eng"
        } else {
            "und"
        };
        merge_cmd.arg("--language").arg(format!("0:{lang}"));
        if !origin.title.is_empty() {
            merge_cmd.arg("--track-name").arg(format!("0:{}", origin.title));
        }
        merge_cmd.arg(&selected_path);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            merge_cmd.creation_flags(0x0800_0000);
        }
        let status = merge_cmd.status().map_err(|_| err_io("mkvmerge çalıştırılamadı."))?;
        if !status.success() && status.code() != Some(1) {
            let _ = std::fs::remove_file(&temp_mkv);
            return Err(err_io("Altyazı MKV içine gömülemedi."));
        }
        if !temp_mkv.is_file() {
            return Err(err_io("Oluşturulan MKV dosyası bulunamadı."));
        }

        // 4. Finalize: replace in-place for normal MKV, or save alongside archive for ZIP/RAR.
        let is_source_mkv = origin
            .source_video
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| e.eq_ignore_ascii_case("mkv"));
        let (final_path, replaced_in_place) = if origin.output_dir.is_none() && is_source_mkv {
            let backup = dest_dir.join(format!(".{stem}.{stamp}.embed.bak"));
            std::fs::rename(&origin.source_video, &backup)
                .map_err(|_| {
                    let _ = std::fs::remove_file(&temp_mkv);
                    err_io("Kaynak MKV dosyası başka bir işlem tarafından kullanılıyor; değiştirilemedi.")
                })?;
            if std::fs::rename(&temp_mkv, &origin.source_video).is_err() {
                let _ = std::fs::rename(&backup, &origin.source_video);
                let _ = std::fs::remove_file(&temp_mkv);
                return Err(err_io("Yeni MKV dosyası yerine taşınamadı."));
            }
            let _ = std::fs::remove_file(&backup);
            (origin.source_video.clone(), true)
        } else {
            let mut candidate = dest_dir.join(format!("{stem}.mkv"));
            if candidate.exists() {
                candidate = dest_dir.join(format!("{stem} (düzeltilmiş).mkv"));
            }
            if std::fs::rename(&temp_mkv, &candidate).is_err() {
                std::fs::copy(&temp_mkv, &candidate).map_err(|_| {
                    let _ = std::fs::remove_file(&temp_mkv);
                    err_io("Yeni MKV dosyası hedef klasöre kaydedilemedi.")
                })?;
                let _ = std::fs::remove_file(&temp_mkv);
            }
            (candidate, false)
        };

        if final_path.is_file()
            && let Some(ref arch) = origin.source_archive
        {
            let _ = crate::settings::cleanup_source_archive_if_enabled(
                arch,
                delete_source_archives,
                &archive_cleanup_mode,
            );
        }
        Ok(EmbedStudioMkvResult {
            output_path: final_path.to_string_lossy().into_owned(),
            replaced_in_place,
            sha256,
        })
    })
    .await
    .map_err(|_| err_io("MKV gömme işlemi tamamlanamadı."))?
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub fn open_selected_subtitle_folder(
    selection_id: u32,
    state: State<'_, SelectedSubtitle>,
) -> Result<(), AppError> {
    let guard = state.selected.lock().map_err(|_| err_io("Dosya seçimi okunamadı."))?;
    let path = guard
        .iter()
        .flatten()
        .find(|(id, _)| *id == selection_id)
        .map(|(_, p)| p.clone())
        .ok_or_else(|| err_invalid("Açık altyazı klasörü bulunamadı."))?;
    let folder = path
        .parent()
        .filter(|p| p.is_dir())
        .ok_or_else(|| err_invalid("Altyazı klasörü bulunamadı."))?;
    std::process::Command::new("explorer.exe")
        .arg(folder)
        .spawn()
        .map_err(|_| err_io("Klasör Gezgin'de açılamadı."))?;
    Ok(())
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn open_subtitle_reference<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    fps: Option<String>,
) -> Result<SubtitleDocumentDto, AppError> {
    let selected = crate::commands::folder_picker::pick_file(window).await?;
    read_selected_subtitle(selected, fps).await
}

#[cfg(not(debug_assertions))]
async fn read_selected_subtitle(
    selected: PathBuf,
    fps: Option<String>,
) -> Result<SubtitleDocumentDto, AppError> {
    tauri::async_runtime::spawn_blocking(move || {
        let (root, name) = selected_path(&selected)?;
        read_subtitle(root, name.to_owned(), fps)
    }).await.map_err(|_| err_io("Altyazı okunamadı."))?
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn audit_selected_subtitle_season<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
) -> Result<serde_json::Value, AppError> {
    let selected = crate::commands::folder_picker::pick_folder(window).await?;
    tauri::async_runtime::spawn_blocking(move || {
        let (root, _) = crate::file_safety::inspect_root(&selected)
            .map_err(|_| err_invalid("Geçerli bir sezon klasörü seçin."))?;
        analyze_season(&root, &AtomicBool::new(false)).map_err(|message| err_invalid(&message))
    }).await.map_err(|_| err_io("Sezon denetimi yarıda kesildi."))?
}

#[cfg(not(debug_assertions))]
fn selected_path(path: &Path) -> Result<(&Path, &str), AppError> {
    let name = path.file_name().and_then(|name| name.to_str())
        .ok_or_else(|| err_invalid("Geçerli bir altyazı dosyası seçin."))?;
    let root = path.parent().filter(|root| root.is_absolute())
        .ok_or_else(|| err_invalid("Altyazı klasörü okunamadı."))?;
    Ok((root, name))
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn write_selected_subtitle<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, SelectedSubtitle>,
    selection_id: u32,
    expected_sha256: String,
    cues: Vec<Cue>,
    format: Option<String>,
    encoding: Option<String>,
) -> Result<String, AppError> {
    let (delete_source_archives, archive_cleanup_mode) = {
        use tauri::Manager;
        app.path()
            .app_local_data_dir()
            .ok()
            .map(|d| crate::settings::read_archive_cleanup_prefs(&d))
            .unwrap_or((true, "permanent".to_owned()))
    };
    let arch_for_cleanup = {
        let sel_guard = state.selected.lock().ok();
        let arch_guard = state.source_archives.lock().ok();
        sel_guard
            .zip(arch_guard)
            .and_then(|(sel, map)| {
                let p = resolve_selection(&sel, selection_id).ok()?;
                map.get(p).cloned()
            })
    };
    let state = Arc::clone(&state.selected);
    tauri::async_runtime::spawn_blocking(move || {
        let selections = state.lock().map_err(|_| err_io("Dosya seçimi okunamadı."))?;
        let selected = resolve_selection(&selections, selection_id)?;
        let (root, name) = selected_path(selected)?;
        let _lease = open_existing_file(root, name)
            .map_err(|_| err_invalid("Kaynak altyazı bulunamadı."))?;
        let raw = fs::read(selected).map_err(|_| err_io("Kaynak altyazı okunamadı."))?;
        if sha256_bytes(&raw) != expected_sha256 {
            return Err(err_invalid("Kaynak dosya değişti; yeniden açın."));
        }
        let output = match (format.as_deref(), encoding.as_deref()) {
            (None, target) => {
                let (_, original_encoding) = crate::subtitle::encoding::decode(&raw)
                    .map_err(|message| err_invalid(&message))?;
                let target_encoding = target.map(crate::subtitle::SrtEncoding::from_label)
                    .transpose().map_err(|message| err_invalid(&message))?;
                crate::subtitle::model::save_srt_versioned_with_encoding(
                    selected, &raw, &cues, target_encoding.unwrap_or(original_encoding),
                )
            }
            (Some(format @ ("srt" | "vtt" | "ass" | "ssa" | "sub" | "sbv" | "lrc" | "ttml" | "txt")), None) => {
                let candidate = selected.with_extension(format);
                let target = if candidate.to_string_lossy().eq_ignore_ascii_case(&selected.to_string_lossy()) {
                    let stem = selected.file_stem().and_then(|s| s.to_str()).unwrap_or("altyazi");
                    selected.with_file_name(format!("{stem}.disaktarilmis.{format}"))
                } else {
                    candidate
                };
                export_subtitle_copy(selected, &target, &cues, None, None)
            }
            _ => return Err(err_invalid("Geçersiz dışa aktarma biçimi.")),
        }.map_err(|message| err_invalid(&message))?;
        if output.is_file()
            && let Some(ref arch) = arch_for_cleanup
        {
            let _ = crate::settings::cleanup_source_archive_if_enabled(
                arch,
                delete_source_archives,
                &archive_cleanup_mode,
            );
        }
        Ok(output.file_name().expect("subtitle output filename").to_string_lossy().into_owned())
    }).await.map_err(|_| err_io("Altyazı kaydedilemedi."))?
}

#[cfg(not(debug_assertions))]
fn resolve_selection(selections: &SubtitleSelections, selection_id: u32) -> Result<&Path, AppError> {
    selections.iter().flatten().find(|(id, _)| *id == selection_id)
        .map(|(_, path)| path.as_path())
        .ok_or_else(|| err_invalid("Altyazı seçimi değişti; dosyayı yeniden açın."))
}

#[cfg(not(debug_assertions))]
struct RecapSelection {
    id: u32,
    files: Vec<(PathBuf, String)>,
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct RecapBatch {
    id: u32,
    files: Vec<RecapDocument>,
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
pub struct RecapDocument {
    name: String,
    cues: Vec<Cue>,
}

#[cfg(not(debug_assertions))]
fn read_recap_bytes(path: &Path) -> Result<(crate::file_safety::OpenedFile, Vec<u8>), AppError> {
    let (root, name) = selected_path(path)?;
    if !path.extension().and_then(|part| part.to_str()).is_some_and(|part| part.eq_ignore_ascii_case("srt")) {
        return Err(err_invalid("Önceki bölüm eşleştirmesi için SRT dosyaları seçin."));
    }
    let lease = open_existing_file(root, name).map_err(|_| err_invalid("Seçilen SRT açılamadı."))?;
    const MAX: u64 = 2 * 1024 * 1024;
    let mut bytes = Vec::new();
    fs::File::open(path).map_err(|_| err_io("SRT okunamadı."))?
        .take(MAX + 1).read_to_end(&mut bytes).map_err(|_| err_io("SRT okunamadı."))?;
    if bytes.len() as u64 > MAX { return Err(err_invalid("Her SRT en fazla 2 MB olabilir.")); }
    Ok((lease, bytes))
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn preview_subtitle_recap_batch<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    state: State<'_, SelectedSubtitle>,
) -> Result<RecapBatch, AppError> {
    let paths = crate::commands::folder_picker::pick_files(window, 20).await?;
    let id = state.next_id.fetch_add(1, Ordering::Relaxed);
    let (batch, files) = tauri::async_runtime::spawn_blocking(move || {
        let mut files = Vec::new();
        let mut documents = Vec::new();
        for path in paths {
            let (_, name) = selected_path(&path)?;
            let (_lease, raw) = read_recap_bytes(&path)?;
            let (cues, _) = parse_srt_bytes(&raw).map_err(|message| err_invalid(&message))?;
            documents.push(RecapDocument { name: name.into(), cues: cues.into_iter()
                .take_while(|cue| cue.start <= 180_000).collect() });
            files.push((path, sha256_bytes(&raw)));
        }
        Ok::<_, AppError>((RecapBatch { id, files: documents }, files))
    }).await.map_err(|_| err_io("SRT önizlemesi hazırlanamadı."))??;
    *state.recap_sources.lock().map_err(|_| err_io("SRT seçimi saklanamadı."))? =
        Some(RecapSelection { id, files });
    Ok(batch)
}

#[cfg(not(debug_assertions))]
#[derive(serde::Deserialize)]
pub struct RecapPatch { index: usize, text: String }

#[cfg(not(debug_assertions))]
#[derive(serde::Deserialize)]
pub struct RecapFilePatches { index: usize, changes: Vec<RecapPatch> }

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
pub struct RecapOutput { source: String, output: Option<String>, error: Option<String> }

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn apply_subtitle_recap_batch(
    state: State<'_, SelectedSubtitle>,
    id: u32,
    files: Vec<RecapFilePatches>,
) -> Result<Vec<RecapOutput>, AppError> {
    let selection = {
        let mut stored = state.recap_sources.lock().map_err(|_| err_io("SRT seçimi okunamadı."))?;
        if !stored.as_ref().is_some_and(|selection| selection.id == id) {
            return Err(err_invalid("Önizleme güncel değil. SRT dosyalarını yeniden seçin."));
        }
        stored.take().expect("matching recap selection")
    };
    tauri::async_runtime::spawn_blocking(move || {
        use std::collections::HashSet;
        let mut seen = HashSet::new();
        if files.is_empty() || files.len() > selection.files.len() {
            return Err(err_invalid("Geçerli bir eşleştirme planı bulunamadı."));
        }
        let mut prepared = Vec::with_capacity(files.len());
        for file in files {
            let (path, digest) = selection.files.get(file.index).ok_or_else(|| err_invalid("SRT seçimi geçersiz."))?;
            if !seen.insert(file.index) || file.changes.is_empty() {
                return Err(err_invalid("SRT eşleştirme listesi geçersiz."));
            }
            let (lease, raw) = read_recap_bytes(path)?;
            if sha256_bytes(&raw) != *digest { return Err(err_invalid("Kaynak SRT önizlemeden sonra değişti.")); }
            let (mut cues, encoding) = parse_srt_bytes(&raw).map_err(|message| err_invalid(&message))?;
            let mut changed = HashSet::new();
            for change in file.changes {
                let cue = cues.get_mut(change.index).filter(|cue| cue.start <= 180_000)
                    .ok_or_else(|| err_invalid("Eşleşme ilk üç dakika içinde olmalı."))?;
                if !changed.insert(change.index) || change.text.trim().is_empty() || change.text.chars().count() > 240
                    || change.text.contains(['\r', '\n']) || change.text.contains("-->") {
                    return Err(err_invalid("Önceki bölüm metni geçersiz."));
                }
                cue.text = change.text;
            }
            let rendered = crate::subtitle::render_srt_text(&cues, "\r\n").map_err(|message| err_invalid(&message))?;
            crate::subtitle::encode_with_encoding(&rendered, encoding).map_err(|message| err_invalid(&message))?;
            prepared.push((path, lease, raw, cues, encoding));
        }
        Ok(prepared.into_iter().map(|(path, _lease, raw, cues, encoding)| {
            let source = path.file_name().unwrap_or_default().to_string_lossy().into_owned();
            match crate::subtitle::model::save_srt_versioned_with_encoding(path, &raw, &cues, encoding) {
                Ok(output) => RecapOutput { source, output: output.file_name().map(|name| name.to_string_lossy().into_owned()), error: None },
                Err(error) => RecapOutput { source, output: None, error: Some(error) },
            }
        }).collect())
    }).await.map_err(|_| err_io("SRT kopyaları kaydedilemedi."))?
}

#[cfg(not(debug_assertions))]
#[derive(serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SelectedSubtitleColumn {
    selection_id: u32,
    expected_sha256: String,
    cues: Vec<Cue>,
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn save_selected_subtitle_pair(
    state: State<'_, SelectedSubtitle>,
    columns: [SelectedSubtitleColumn; 2],
) -> Result<Vec<String>, AppError> {
    let state = Arc::clone(&state.selected);
    tauri::async_runtime::spawn_blocking(move || {
        let selections = state.lock().map_err(|_| err_io("Dosya seçimi okunamadı."))?;
        let mut prepared = Vec::with_capacity(2);
        let mut directory_handles = Vec::with_capacity(2);
        let mut identities = Vec::with_capacity(2);
        for column in columns {
            let selected = resolve_selection(&selections, column.selection_id)?;
            if !selected.extension().and_then(|ext| ext.to_str()).is_some_and(|ext| ext.eq_ignore_ascii_case("srt")) {
                return Err(err_invalid("Çift kayıt için iki SRT dosyası seçin."));
            }
            let (root, name) = selected_path(selected)?;
            let (path, parents) = crate::file_safety::open_containing_directories(root, name)
                .map_err(|_| err_invalid("Altyazı klasörü doğrulanamadı."))?;
            directory_handles.push(parents);
            let mut file = open_existing_file(root, name)
                .map_err(|_| err_invalid("Kaynak SRT dosyası bulunamadı."))?;
            if identities.contains(&file.identity()) {
                return Err(err_invalid("Aynı altyazı iki sütunda birden kaydedilemez."));
            }
            identities.push(file.identity());
            let mut raw = Vec::new();
            file.reader().read_to_end(&mut raw).map_err(|_| err_io("Kaynak SRT okunamadı."))?;
            if sha256_bytes(&raw) != column.expected_sha256 {
                return Err(err_invalid("Altyazı değişti; yeniden açın. Hiçbir dosya kaydedilmedi."));
            }
            prepared.push(DualEditorSaveColumn { path, saved_raw: raw, cues: column.cues,
                active_editor_override: None, is_working_copy: false });
        }
        let saved = save_dual_editors(&prepared).map_err(|message| err_invalid(&message))?;
        Ok(saved.into_iter().map(|column| sha256_bytes(&column.saved_raw)).collect())
    }).await.map_err(|_| err_io("Çift altyazı kaydedilemedi."))?
}

#[cfg(not(debug_assertions))]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SavedInPlaceSubtitleDto {
    pub file_name: String,
    pub sha256: String,
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub async fn save_selected_subtitle_in_place<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, SelectedSubtitle>,
    selection_id: u32,
    expected_sha256: String,
    cues: Vec<Cue>,
    confirmed: bool,
    encoding: Option<String>,
) -> Result<SavedInPlaceSubtitleDto, AppError> {
    if !confirmed {
        return Err(err_invalid("Kaynak SRT üzerine yazmak için açık onay gerekli."));
    }
    let (delete_source_archives, archive_cleanup_mode) = {
        use tauri::Manager;
        app.path()
            .app_local_data_dir()
            .ok()
            .map(|d| crate::settings::read_archive_cleanup_prefs(&d))
            .unwrap_or((true, "permanent".to_owned()))
    };
    let arch_for_cleanup = {
        let sel_guard = state.selected.lock().ok();
        let arch_guard = state.source_archives.lock().ok();
        sel_guard
            .zip(arch_guard)
            .and_then(|(sel, map)| {
                let p = resolve_selection(&sel, selection_id).ok()?;
                map.get(p).cloned()
            })
    };
    let state = Arc::clone(&state.selected);
    tauri::async_runtime::spawn_blocking(move || {
        let selections = state.lock().map_err(|_| err_io("Dosya seçimi okunamadı."))?;
        let selected = resolve_selection(&selections, selection_id)?;
        if !selected
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| e.eq_ignore_ascii_case("srt"))
        {
            return Err(err_invalid("Yerinde kayıt yalnız SRT dosyaları için desteklenir."));
        }
        let (root, name) = selected_path(selected)?;
        let _lease = open_existing_file(root, name)
            .map_err(|_| err_invalid("Kaynak SRT dosyası bulunamadı."))?;
        let raw = fs::read(selected).map_err(|_| err_io("Kaynak SRT okunamadı."))?;
        if sha256_bytes(&raw) != expected_sha256 {
            return Err(err_invalid("Kaynak SRT dışarıdan değişmiş; üzerine yazılmadı."));
        }
        drop(_lease);
        let target_encoding = encoding.as_deref().map(crate::subtitle::SrtEncoding::from_label)
            .transpose().map_err(|message| err_invalid(&message))?;
        let saved_bytes = crate::subtitle::model::save_srt_in_place_with_encoding(selected, &raw, &cues, target_encoding)
            .map_err(|message| err_invalid(&message))?;
        if let Some(ref arch) = arch_for_cleanup {
            let _ = crate::settings::cleanup_source_archive_if_enabled(
                arch,
                delete_source_archives,
                &archive_cleanup_mode,
            );
        }
        Ok(SavedInPlaceSubtitleDto {
            file_name: name.to_owned(),
            sha256: sha256_bytes(&saved_bytes),
        })
    })
    .await
    .map_err(|_| err_io("SRT yerinde kaydedilemedi."))?
}

// ---------------------------------------------------------------------------
// Cross-mode Subtitle Studio capabilities: Turkish Dictionary, Word COM,
// Session-only Translation, Video Preview, Auto-Sync (Single + Batch),
// Episode Pairing, and Draft Session (.inceleme.json) Save/Load.
// ---------------------------------------------------------------------------

#[tauri::command]
pub async fn inspect_native_turkish_subtitle(
    cues: Vec<Cue>,
    stem_hint: Option<String>,
) -> Result<crate::subtitle::NativeTurkishReviewReport, AppError> {
    let hint = stem_hint.unwrap_or_default();
    tauri::async_runtime::spawn_blocking(move || {
        Ok(crate::subtitle::inspect_cues_turkish_dictionary(&cues, &hint))
    })
    .await
    .map_err(|_| err_io("Türkçe sözlük denetimi tamamlanamadı."))?
}

#[tauri::command]
pub fn apply_native_turkish_proposals(
    cues: Vec<Cue>,
    proposals: Vec<crate::subtitle::NativeTurkishProposal>,
) -> Vec<Cue> {
    crate::subtitle::apply_accepted_turkish_proposals(&cues, &proposals)
}

#[cfg(windows)]
#[tauri::command]
pub async fn diagnose_word_subtitle_connection() -> Result<crate::subtitle::word_com::WordDiagnosisDto, AppError> {
    tauri::async_runtime::spawn_blocking(|| {
        Ok(crate::subtitle::word_com::diagnose_word_com(&AtomicBool::new(false)))
    })
    .await
    .map_err(|_| err_io("Microsoft Word tanı denetimi tamamlanamadı."))?
}

#[cfg(windows)]
#[tauri::command]
pub async fn inspect_word_subtitle_cues(
    cues: Vec<Cue>,
) -> Result<Vec<crate::subtitle::NativeTurkishProposal>, AppError> {
    tauri::async_runtime::spawn_blocking(move || {
        crate::subtitle::word_com::inspect_cues_with_word(&cues, &AtomicBool::new(false))
            .map_err(|m| err_invalid(&m))
    })
    .await
    .map_err(|_| err_io("Microsoft Word denetimi yarıda kesildi."))?
}

#[cfg(windows)]
fn ensure_translation_key_from_settings<R: tauri::Runtime>(
    app: &tauri::AppHandle<R>,
    state: &crate::subtitle::translation::TranslationSessionState,
) {
    if let Ok(st) = state.status()
        && st.active
    {
        return;
    }
    if let Some(stored) = crate::commands::release_preferences::load_stored_google_api_key(app) {
        let _ = state.set_session_key(
            crate::subtitle::translation::TranslationProvider::Gemini,
            &stored,
            None,
        );
    } else if let Some(stored) = crate::commands::release_preferences::load_stored_service_key(
        app,
        crate::commands::release_preferences::ServiceKey::Deepl,
    ) {
        let _ = state.set_session_key(
            crate::subtitle::translation::TranslationProvider::DeepL,
            &stored,
            None,
        );
    } else if let Some(stored) = crate::commands::release_preferences::load_stored_service_key(
        app,
        crate::commands::release_preferences::ServiceKey::Microsoft,
    ) {
        let (key, region) = match stored.rsplit_once('@') {
            Some((k, r)) if !k.trim().is_empty() && !r.trim().is_empty() => (k.trim(), Some(r.trim())),
            _ => (stored.trim(), None),
        };
        let _ = state.set_session_key(
            crate::subtitle::translation::TranslationProvider::MicrosoftTranslator,
            key,
            region,
        );
    }
}

#[cfg(windows)]
#[tauri::command]
pub fn get_translation_session_status<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    state: State<'_, crate::subtitle::translation::TranslationSessionState>,
) -> Result<crate::subtitle::translation::TranslationSessionStatusDto, AppError> {
    ensure_translation_key_from_settings(&app, &state);
    state.status().map_err(|m| err_io(&m))
}

#[cfg(windows)]
#[tauri::command]
pub fn set_translation_session_key(
    provider: crate::subtitle::translation::TranslationProvider,
    api_key: String,
    region: Option<String>,
    state: State<'_, crate::subtitle::translation::TranslationSessionState>,
) -> Result<crate::subtitle::translation::TranslationSessionStatusDto, AppError> {
    state
        .set_session_key(provider, &api_key, region.as_deref())
        .map_err(|m| err_invalid(&m))
}

#[cfg(windows)]
#[tauri::command]
pub fn clear_translation_session_key(
    state: State<'_, crate::subtitle::translation::TranslationSessionState>,
) -> Result<crate::subtitle::translation::TranslationSessionStatusDto, AppError> {
    state.clear().map_err(|m| err_io(&m))
}

#[cfg(windows)]
#[tauri::command]
pub async fn translate_subtitle_cues_session<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    cues: Vec<Cue>,
    indices: Vec<usize>,
    target_lang: Option<String>,
    state: State<'_, crate::subtitle::translation::TranslationSessionState>,
) -> Result<Vec<Cue>, AppError> {
    let lang = target_lang.unwrap_or_else(|| "tr".to_owned());
    ensure_translation_key_from_settings(&app, &state);
    // Perform synchronous WinHTTP call on blocking pool while borrowing state safely via app handle
    let status = state.status().map_err(|m| err_io(&m))?;
    if !status.active {
        return Err(err_invalid("Önce Ayarlar'dan Gemini API anahtarı kaydedin veya Çeviri penceresinden anahtar girin."));
    }
    state
        .translate_cues(&cues, &indices, &lang)
        .map_err(|m| err_io(&m))
}

#[cfg(windows)]
#[derive(Default)]
pub struct SubtitleStudioExtras {
    pub pairing_folder: std::sync::Mutex<Option<PathBuf>>,
    pairing_files: std::sync::Mutex<Option<Vec<PathBuf>>>,
    pairing_extracts: std::sync::Mutex<Vec<PathBuf>>,
    pub batch_sync: std::sync::Mutex<Option<StagedBatchAutoSync>>,
}

#[cfg(windows)]
pub struct StagedBatchAutoSync {
    pub folder: PathBuf,
    pub items: Vec<StagedAutoSyncItem>,
}

#[cfg(windows)]
pub struct StagedAutoSyncItem {
    pub subtitle_name: String,
    pub subtitle_sha256: String,
    pub video_name: String,
    pub video_size: u64,
    pub staged_name: String,
    pub proposed_cues: Vec<Cue>,
}

#[cfg(windows)]
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SingleAutoSyncResultDto {
    pub video_name: String,
    pub state: String,
    pub offset_ms: Option<i64>,
    pub scale: Option<f64>,
    pub reasons: Vec<String>,
    pub proposed_cues: Option<Vec<Cue>>,
}

#[cfg(windows)]
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BatchAutoSyncRowDto {
    pub subtitle_name: String,
    pub video_name: String,
    pub state: String,
    pub offset_ms: Option<i64>,
    pub scale: Option<f64>,
    pub detail: String,
    pub staged_name: Option<String>,
}

#[cfg(windows)]
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct BatchAutoSyncReportDto {
    pub folder: String,
    pub items: Vec<BatchAutoSyncRowDto>,
    pub ready_count: usize,
}

#[cfg(all(windows, not(debug_assertions)))]
#[tauri::command]
pub async fn select_studio_preview_video<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    selected_subtitles: State<'_, SelectedSubtitle>,
    selection_id: Option<u32>,
    pairing: Option<bool>,
    extras: State<'_, SubtitleStudioExtras>,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
) -> Result<crate::video_preview::StudioVideoPreviewDto, AppError> {
    let folder = selection_id.and_then(|id| {
        selected_subtitles.selected.lock().ok()?.iter().flatten()
            .find(|(selected, _)| *selected == id)
            .and_then(|(_, path)| path.parent().map(Path::to_path_buf))
            .filter(|path| path.is_dir())
    });
    let folder = if pairing == Some(true) {
        extras.pairing_folder.lock().ok().and_then(|folder| folder.clone())
    } else {
        folder
    };
    prepare_selected_preview_video(window, preview_state, folder).await
}

#[cfg(all(windows, debug_assertions))]
#[tauri::command]
pub async fn select_studio_preview_video<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
) -> Result<crate::video_preview::StudioVideoPreviewDto, AppError> {
    prepare_selected_preview_video(window, preview_state, None).await
}

#[cfg(windows)]
async fn prepare_selected_preview_video<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
    folder: Option<PathBuf>,
) -> Result<crate::video_preview::StudioVideoPreviewDto, AppError> {
    let selected = crate::commands::folder_picker::pick_file_from(window, folder).await?;
    let app = preview_state.inner();
    // Run FFprobe / instant stream-copy remux without blocking UI
    let path_clone = selected.clone();
    // SAFETY: StudioVideoPreviewState lives in Tauri's managed state for the full process lifetime.
    let ptr = app as *const crate::video_preview::StudioVideoPreviewState as usize;
    tauri::async_runtime::spawn_blocking(move || {
        let st = unsafe { &*(ptr as *const crate::video_preview::StudioVideoPreviewState) };
        crate::video_preview::prepare_video_preview(st, &path_clone, None)
    })
    .await
    .map_err(|_| err_io("Video önizlemesi hazırlanamadı."))?
}

#[cfg(windows)]
#[tauri::command]
pub async fn preview_pairing_video(
    video_name: String,
    extras: State<'_, SubtitleStudioExtras>,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
) -> Result<crate::video_preview::StudioVideoPreviewDto, AppError> {
    let target_name = video_name.trim();
    if target_name.is_empty() {
        return Err(err_invalid("Önizlenecek video seçilmedi."));
    }
    let found = {
        let guard = extras
            .pairing_files
            .lock()
            .map_err(|_| err_io("Eşleştirme kaynakları okunamadı."))?;
        guard.as_ref().and_then(|files| {
            files.iter().find(|p| {
                p.file_name()
                    .and_then(|n| n.to_str())
                    .is_some_and(|n| n.eq_ignore_ascii_case(target_name))
            }).cloned()
        })
    };
    let path = found.ok_or_else(|| err_invalid("Seçilen video eşleştirme listesinde bulunamadı."))?;
    let app = preview_state.inner();
    let ptr = app as *const crate::video_preview::StudioVideoPreviewState as usize;
    tauri::async_runtime::spawn_blocking(move || {
        let st = unsafe { &*(ptr as *const crate::video_preview::StudioVideoPreviewState) };
        crate::video_preview::prepare_video_preview(st, &path, None)
    })
    .await
    .map_err(|_| err_io("Video önizlemesi hazırlanamadı."))?
}

#[cfg(windows)]
#[tauri::command]
pub async fn transcode_studio_preview_video(
    token: String,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
) -> Result<crate::video_preview::StudioVideoPreviewDto, AppError> {
    let app = preview_state.inner();
    // SAFETY: StudioVideoPreviewState lives in Tauri's managed state for the full process lifetime.
    let ptr = app as *const crate::video_preview::StudioVideoPreviewState as usize;
    tauri::async_runtime::spawn_blocking(move || {
        let st = unsafe { &*(ptr as *const crate::video_preview::StudioVideoPreviewState) };
        crate::video_preview::transcode_leased_preview_fallback(st, &token, None)
    })
    .await
    .map_err(|_| err_io("Uyumlu video akışı hazırlanamadı."))?
}

#[cfg(windows)]
#[tauri::command]
pub async fn seek_studio_preview_video(
    token: String,
    start_ms: i64,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
) -> Result<crate::video_preview::StudioVideoPreviewDto, AppError> {
    let app = preview_state.inner();
    // SAFETY: StudioVideoPreviewState lives in Tauri's managed state for the full process lifetime.
    let ptr = app as *const crate::video_preview::StudioVideoPreviewState as usize;
    tauri::async_runtime::spawn_blocking(move || {
        let st = unsafe { &*(ptr as *const crate::video_preview::StudioVideoPreviewState) };
        crate::video_preview::seek_leased_preview_window(st, &token, start_ms, None)
    })
    .await
    .map_err(|_| err_io("Video konumuna atlanamadı."))?
}

#[cfg(windows)]
fn write_live_preview_srt(cues: &[Cue]) -> Option<PathBuf> {
    if cues.is_empty() {
        return None;
    }
    static SLOT_FLIP: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);
    let dir = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(std::env::temp_dir)
        .join("MediAsist")
        .join("Oturumlar")
        .join("onizleme");
    let _ = fs::create_dir_all(&dir);
    let use_b = SLOT_FLIP.fetch_xor(true, std::sync::atomic::Ordering::AcqRel);
    let (current_name, stale_name) = if use_b {
        ("live-b.srt", "live-a.srt")
    } else {
        ("live-a.srt", "live-b.srt")
    };
    let path = dir.join(current_name);
    let bytes = crate::subtitle::srt_bytes_utf8_bom(cues).ok()?;
    fs::write(&path, &bytes).ok()?;
    let _ = fs::remove_file(dir.join(stale_name));
    Some(path)
}

#[cfg(windows)]
#[tauri::command]
pub fn detect_native_video_engine() -> crate::native_player::NativePlayerEngineDto {
    crate::native_player::detect_native_player_engine()
}

#[cfg(windows)]
#[tauri::command]
pub fn native_video_open<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    token: String,
    start_ms: u64,
    auto_play: bool,
    cues: Option<Vec<Cue>>,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
    player_state: State<'_, crate::native_player::NativeVideoPlayerState>,
) -> Result<(), AppError> {
    let source = preview_state
        .leased_source_path(&token)
        .ok_or_else(|| err_invalid("Önizleme videosu oturumu bulunamadı."))?;
    let hwnd = window
        .hwnd()
        .map_err(|_| err_io("Pencere tutamacı alınamadı."))?;
    let sub_path = cues.as_deref().and_then(write_live_preview_srt);
    player_state
        .open_media(hwnd.0 as usize, source, start_ms, auto_play, sub_path)
        .map_err(|m| err_io(&m))
}

#[cfg(windows)]
#[tauri::command]
pub fn native_video_set_bounds<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    x: i32,
    y: i32,
    width: i32,
    height: i32,
    visible: bool,
    player_state: State<'_, crate::native_player::NativeVideoPlayerState>,
) -> Result<(), AppError> {
    let hwnd = window
        .hwnd()
        .map_err(|_| err_io("Pencere tutamacı alınamadı."))?;
    player_state
        .set_bounds(hwnd.0 as usize, x, y, width, height, visible)
        .map_err(|m| err_io(&m))
}

#[cfg(windows)]
#[tauri::command]
pub fn native_video_seek(
    time_ms: u64,
    auto_play: bool,
    player_state: State<'_, crate::native_player::NativeVideoPlayerState>,
) -> Result<(), AppError> {
    player_state.seek(time_ms, auto_play).map_err(|m| err_io(&m))
}

#[cfg(windows)]
#[tauri::command]
pub fn native_video_set_pause(
    paused: bool,
    player_state: State<'_, crate::native_player::NativeVideoPlayerState>,
) -> Result<(), AppError> {
    player_state.set_pause(paused).map_err(|m| err_io(&m))
}

#[cfg(windows)]
#[tauri::command]
pub fn native_video_set_rate(
    rate: f32,
    player_state: State<'_, crate::native_player::NativeVideoPlayerState>,
) -> Result<(), AppError> {
    player_state.set_rate(rate).map_err(|m| err_io(&m))
}

#[cfg(windows)]
#[tauri::command]
pub async fn native_video_set_audio_track(
    id: i32,
    player_state: State<'_, crate::native_player::NativeVideoPlayerState>,
) -> Result<(), AppError> {
    player_state.set_audio_track(id).map_err(|message| err_io(&message))
}

#[cfg(windows)]
#[tauri::command]
pub fn native_video_set_volume(
    volume: u8,
    player_state: State<'_, crate::native_player::NativeVideoPlayerState>,
) -> Result<(), AppError> {
    player_state.set_volume(volume).map_err(|m| err_io(&m))
}

#[cfg(windows)]
#[tauri::command]
pub fn native_video_get_status(
    player_state: State<'_, crate::native_player::NativeVideoPlayerState>,
) -> crate::native_player::NativeVideoStatusDto {
    player_state.poll_status()
}

#[cfg(windows)]
#[tauri::command]
pub fn native_video_update_subtitles(
    cues: Vec<Cue>,
    player_state: State<'_, crate::native_player::NativeVideoPlayerState>,
) -> Result<(), AppError> {
    if let Some(sub_path) = write_live_preview_srt(&cues) {
        player_state.set_subtitle(sub_path).map_err(|m| err_io(&m))?;
    }
    Ok(())
}

#[cfg(windows)]
#[tauri::command]
pub fn native_video_close(
    player_state: State<'_, crate::native_player::NativeVideoPlayerState>,
) {
    player_state.close();
}

#[cfg(windows)]
#[tauri::command]
pub async fn analyze_selected_auto_sync<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    cues: Vec<Cue>,
    preview_state: State<'_, crate::video_preview::StudioVideoPreviewState>,
    preview_token: Option<String>,
) -> Result<SingleAutoSyncResultDto, AppError> {
    let ffmpeg_dir = crate::video_preview::discover_verified_tool_folder("ffmpeg", None)
        .ok_or_else(|| err_invalid("Otomatik senkron için onaylı FFmpeg ve FFprobe gerekli."))?;
    let video = match preview_token {
        Some(token) => preview_state.leased_source_path(&token)
            .ok_or_else(|| err_invalid("Önizleme videosu oturumu bulunamadı; videoyu yeniden seçin."))?,
        None => crate::commands::folder_picker::pick_file(window).await?,
    };
    tauri::async_runtime::spawn_blocking(move || {
        let video_name = video
            .file_name()
            .and_then(|n| n.to_str())
            .ok_or_else(|| err_invalid("Geçerli bir video dosyası seçin."))?
            .to_owned();
        let root = video
            .parent()
            .filter(|p| p.is_absolute())
            .ok_or_else(|| err_invalid("Video klasörü okunamadı."))?;
        let cancel = AtomicBool::new(false);
        let speech = crate::subtitle::speech_activity::extract_speech_activity(
            &ffmpeg_dir,
            root,
            &video_name,
            &cancel,
            crate::subtitle::speech_activity::speech_band_vad_classifier(),
        )
        .map_err(|m| err_io(&m))?;
        let alignment =
            crate::subtitle::auto_sync::assess(&cues, &speech.frames, &cancel).map_err(|m| err_invalid(&m))?;
        Ok(match alignment {
            crate::subtitle::auto_sync::Alignment::Proposal {
                scale,
                offset_ms,
                cues: next_cues,
            } => SingleAutoSyncResultDto {
                video_name,
                state: "Kayda uygun".to_owned(),
                offset_ms: Some(offset_ms),
                scale: Some(scale),
                reasons: Vec::new(),
                proposed_cues: Some(next_cues),
            },
            crate::subtitle::auto_sync::Alignment::Aligned => SingleAutoSyncResultDto {
                video_name,
                state: "Uyumlu görünüyor".to_owned(),
                offset_ms: Some(0),
                scale: Some(1.0),
                reasons: Vec::new(),
                proposed_cues: None,
            },
            crate::subtitle::auto_sync::Alignment::Review(reasons) => SingleAutoSyncResultDto {
                video_name,
                state: "İnceleme gerekli".to_owned(),
                offset_ms: None,
                scale: None,
                reasons: reasons.into_iter().map(str::to_owned).collect(),
                proposed_cues: None,
            },
        })
    })
    .await
    .map_err(|_| err_io("Otomatik senkron analizi tamamlanamadı."))?
}

#[cfg(windows)]
pub fn run_batch_auto_sync_in_folder(
    folder: &Path,
    ffmpeg_dir: &Path,
    cancel: &AtomicBool,
) -> Result<(BatchAutoSyncReportDto, StagedBatchAutoSync), AppError> {
    let (root, _) = crate::file_safety::inspect_root(folder)
        .map_err(|_| err_invalid("Geçerli bir klasör seçin."))?;
    let entries = fs::read_dir(&root).map_err(|e| err_io(&format!("Klasör okunamadı: {e}")))?;
    let mut videos = Vec::new();
    let mut subtitles = Vec::new();
    for entry in entries.flatten() {
        let p = entry.path();
        if !p.is_file() {
            continue;
        }
        let ext = p
            .extension()
            .and_then(|e| e.to_str())
            .map(|e| format!(".{}", e.to_ascii_lowercase()))
            .unwrap_or_default();
        let name_lower = p
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or_default()
            .to_ascii_lowercase();
        if name_lower.contains(".mediasist.oneri.") || name_lower.contains(".mediasist.senkron.") {
            continue;
        }
        if crate::subtitle::pairing::VIDEO_EXTENSIONS.contains(&ext.as_str()) {
            videos.push(p);
        } else if ext == ".srt" {
            subtitles.push(p);
        }
    }
    videos.sort();
    subtitles.sort();
    if videos.is_empty() || subtitles.is_empty() {
        return Err(err_invalid(
            "Seçilen klasörde eşleştirilecek video ve SRT altyazı bulunamadı.",
        ));
    }

    let plan = crate::subtitle::plan_subtitle_pairing(
        &videos, &subtitles, None, true, false, Some(true), Some(true),
    );
    let mut rows = Vec::new();
    let mut staged_items = Vec::new();

    for row in plan {
        let sub_path = PathBuf::from(&row.source);
        let sub_name = sub_path
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or(&row.source)
            .to_owned();
        let Some(video_str) = row.video else {
            rows.push(BatchAutoSyncRowDto {
                subtitle_name: sub_name,
                video_name: "—".to_owned(),
                state: "İnceleme gerekli".to_owned(),
                offset_ms: None,
                scale: None,
                detail: row.state,
                staged_name: None,
            });
            continue;
        };
        let vid_path = PathBuf::from(&video_str);
        let vid_name = vid_path
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or(&video_str)
            .to_owned();

        let raw = match fs::read(&sub_path) {
            Ok(b) => b,
            Err(e) => {
                rows.push(BatchAutoSyncRowDto {
                    subtitle_name: sub_name,
                    video_name: vid_name,
                    state: "İnceleme gerekli".to_owned(),
                    offset_ms: None,
                    scale: None,
                    detail: format!("SRT okunamadı: {e}"),
                    staged_name: None,
                });
                continue;
            }
        };
        let sub_sha = sha256_bytes(&raw);
        let cues = match parse_srt_bytes_lenient(&raw) {
            Ok((c, _)) => c,
            Err(m) => {
                rows.push(BatchAutoSyncRowDto {
                    subtitle_name: sub_name,
                    video_name: vid_name,
                    state: "İnceleme gerekli".to_owned(),
                    offset_ms: None,
                    scale: None,
                    detail: m,
                    staged_name: None,
                });
                continue;
            }
        };
        let vid_size = fs::metadata(&vid_path).map(|m| m.len()).unwrap_or(0);
        let speech = match crate::subtitle::speech_activity::extract_speech_activity(
            ffmpeg_dir,
            &root,
            &vid_name,
            cancel,
            crate::subtitle::speech_activity::speech_band_vad_classifier(),
        ) {
            Ok(s) => s,
            Err(m) => {
                rows.push(BatchAutoSyncRowDto {
                    subtitle_name: sub_name,
                    video_name: vid_name,
                    state: "İnceleme gerekli".to_owned(),
                    offset_ms: None,
                    scale: None,
                    detail: m,
                    staged_name: None,
                });
                continue;
            }
        };

        match crate::subtitle::auto_sync::assess(&cues, &speech.frames, cancel) {
            Ok(crate::subtitle::auto_sync::Alignment::Proposal {
                scale,
                offset_ms,
                cues: next_cues,
            }) => {
                let stem = sub_path
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .unwrap_or("altyazi");
                let staged_name = format!("{stem}.MediAsist.oneri.srt");
                let staged_path = root.join(&staged_name);
                let _ = fs::remove_file(&staged_path);
                if let Ok(payload) = crate::subtitle::srt_bytes_utf8_bom(&next_cues)
                    && crate::subtitle::model::exclusive_write_fsync(&staged_path, &payload).is_ok()
                {
                    staged_items.push(StagedAutoSyncItem {
                        subtitle_name: sub_name.clone(),
                        subtitle_sha256: sub_sha,
                        video_name: vid_name.clone(),
                        video_size: vid_size,
                        staged_name: staged_name.clone(),
                        proposed_cues: next_cues,
                    });
                    rows.push(BatchAutoSyncRowDto {
                        subtitle_name: sub_name,
                        video_name: vid_name,
                        state: "Kayda uygun".to_owned(),
                        offset_ms: Some(offset_ms),
                        scale: Some(scale),
                        detail: format!("Kayma: {offset_ms:+} ms · Ölçek: {scale:.6}"),
                        staged_name: Some(staged_name),
                    });
                }
            }
            Ok(crate::subtitle::auto_sync::Alignment::Aligned) => {
                rows.push(BatchAutoSyncRowDto {
                    subtitle_name: sub_name,
                    video_name: vid_name,
                    state: "Uyumlu görünüyor".to_owned(),
                    offset_ms: Some(0),
                    scale: Some(1.0),
                    detail: "Zamanlama konuşma kanalıyla zaten uyumlu.".to_owned(),
                    staged_name: None,
                });
            }
            Ok(crate::subtitle::auto_sync::Alignment::Review(reasons)) => {
                rows.push(BatchAutoSyncRowDto {
                    subtitle_name: sub_name,
                    video_name: vid_name,
                    state: "İnceleme gerekli".to_owned(),
                    offset_ms: None,
                    scale: None,
                    detail: reasons.join(" "),
                    staged_name: None,
                });
            }
            Err(m) => {
                rows.push(BatchAutoSyncRowDto {
                    subtitle_name: sub_name,
                    video_name: vid_name,
                    state: "İnceleme gerekli".to_owned(),
                    offset_ms: None,
                    scale: None,
                    detail: m,
                    staged_name: None,
                });
            }
        }
    }

    let ready_count = staged_items.len();
    let folder_name = root
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("Klasör")
        .to_owned();
    Ok((
        BatchAutoSyncReportDto {
            folder: folder_name,
            items: rows,
            ready_count,
        },
        StagedBatchAutoSync {
            folder: root,
            items: staged_items,
        },
    ))
}

#[cfg(windows)]
pub fn publish_staged_batch_auto_sync(staged: StagedBatchAutoSync) -> Result<Vec<String>, AppError> {
    if staged.items.is_empty() {
        return Err(err_invalid("Yayınlanacak uygun otomatik senkron önerisi yok."));
    }
    let mut published = Vec::with_capacity(staged.items.len());
    for item in staged.items {
        let sub_path = staged.folder.join(&item.subtitle_name);
        let vid_path = staged.folder.join(&item.video_name);
        let _sub_lease = open_existing_file(&staged.folder, &item.subtitle_name)
            .map_err(|_| err_invalid("Kaynak SRT dosyası bulunamadı."))?;
        let _vid_lease = open_existing_file(&staged.folder, &item.video_name)
            .map_err(|_| err_invalid("Kaynak video dosyası bulunamadı."))?;
        let current_raw = fs::read(&sub_path).map_err(|_| err_io("Kaynak SRT okunamadı."))?;
        if sha256_bytes(&current_raw) != item.subtitle_sha256 {
            return Err(err_invalid(&format!(
                "Kaynak SRT değişti; yayınlama durduruldu: {}",
                item.subtitle_name
            )));
        }
        let current_vid_size = fs::metadata(&vid_path).map(|m| m.len()).unwrap_or(0);
        if current_vid_size != item.video_size {
            return Err(err_invalid(&format!(
                "Kaynak video değişti; yayınlama durduruldu: {}",
                item.video_name
            )));
        }
        let stem = sub_path
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("altyazi");
        let payload =
            crate::subtitle::srt_bytes_utf8_bom(&item.proposed_cues).map_err(|m| err_invalid(&m))?;
        let mut written_name = None;
        for ver in 1..10_000u32 {
            let candidate_name = format!("{stem}.MediAsist.senkron.v{ver}.srt");
            let candidate_path = staged.folder.join(&candidate_name);
            match crate::subtitle::model::exclusive_write_fsync(&candidate_path, &payload) {
                Ok(()) => {
                    written_name = Some(candidate_name);
                    break;
                }
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(e) => return Err(err_io(&format!("Senkron SRT yazılamadı: {e}"))),
            }
        }
        let out_name = written_name.ok_or_else(|| err_io("Yeni senkron sürüm adı üretilemedi."))?;
        let _ = fs::remove_file(staged.folder.join(&item.staged_name));
        published.push(out_name);
    }
    Ok(published)
}

#[cfg(windows)]
#[tauri::command]
pub async fn analyze_batch_auto_sync<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    extras: State<'_, SubtitleStudioExtras>,
    jobs: State<'_, super::release_jobs::ReleaseJobCenter>,
) -> Result<BatchAutoSyncReportDto, AppError> {
    let ffmpeg_dir = crate::video_preview::discover_verified_tool_folder("ffmpeg", None)
        .ok_or_else(|| err_invalid("Toplu otomatik senkron için onaylı FFmpeg ve FFprobe gerekli."))?;
    let folder = crate::commands::folder_picker::pick_folder(window).await?;
    let folder_label = folder
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("Klasör")
        .to_owned();
    let (job_id, cancel_tok) = jobs.start_job(
        &format!("Toplu Otomatik Senkron · {folder_label}"),
        "Eşleşen video ve SRT çiftleri analiz ediliyor…",
    );
    let run_res = tauri::async_runtime::spawn_blocking(move || {
        run_batch_auto_sync_in_folder(&folder, &ffmpeg_dir, &cancel_tok)
    })
    .await
    .map_err(|_| err_io("Toplu senkron analizi yarıda kesildi."))?;

    match run_res {
        Ok((report, staged)) => {
            jobs.finish_job(
                &job_id,
                "done",
                &format!(
                    "{} altyazı incelendi · {} tanesi kayda uygun.",
                    report.items.len(),
                    report.ready_count
                ),
            );
            *extras
                .batch_sync
                .lock()
                .map_err(|_| err_io("Toplu senkron durumu saklanamadı."))? = Some(staged);
            Ok(report)
        }
        Err(err) => {
            jobs.finish_job(&job_id, "failed", &err.message);
            Err(err)
        }
    }
}

#[cfg(windows)]
#[tauri::command]
pub async fn publish_batch_auto_sync(
    extras: State<'_, SubtitleStudioExtras>,
    subtitle_names: Option<Vec<String>>,
) -> Result<Vec<String>, AppError> {
    let staged = {
        let mut batch = extras.batch_sync.lock()
            .map_err(|_| err_io("Toplu senkron durumu okunamadı."))?;
        let staged = batch.as_mut()
            .ok_or_else(|| err_invalid("Önce bir klasör için toplu otomatik senkron analizi çalıştırın."))?;
        if let Some(names) = subtitle_names {
            if names.is_empty() || names.iter().any(|name| !staged.items.iter().any(|item| item.subtitle_name == *name)) {
                return Err(err_invalid("Geçerli bir senkron önerisi seçin."));
            }
            let (selected, remaining) = std::mem::take(&mut staged.items).into_iter()
                .partition(|item| names.contains(&item.subtitle_name));
            staged.items = remaining;
            StagedBatchAutoSync { folder: staged.folder.clone(), items: selected }
        } else {
            batch.take().expect("batch is present")
        }
    };
    tauri::async_runtime::spawn_blocking(move || publish_staged_batch_auto_sync(staged))
        .await
        .map_err(|_| err_io("Senkron dosyaları yayınlanamadı."))?
}

#[cfg(windows)]
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SubtitlePairingRowDto {
    pub source_name: String,
    pub episode: Option<String>,
    pub video_name: Option<String>,
    pub target_name: Option<String>,
    pub state: String,
    pub blocked: bool,
}

#[cfg(windows)]
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SubtitlePairingPreviewDto {
    pub folder: String,
    pub videos: Vec<String>,
    pub rows: Vec<SubtitlePairingRowDto>,
    pub ready_moves: usize,
}

#[cfg(windows)]
fn collect_pairing_folder(folder: &Path) -> Result<Vec<PathBuf>, AppError> {
    let (_, _) = crate::file_safety::inspect_root(folder)
        .map_err(|_| err_invalid("Geçerli bir kaynak klasörü seçin."))?;
    let root = folder;
    let inventory = crate::archive::inventory(&root, &AtomicBool::new(false))
        .map_err(|_| err_io("Eşleştirme klasörü okunamadı."))?;
    Ok(inventory.entries.into_iter().map(|entry| root.join(entry.relative)).collect())
}

#[cfg(all(windows, not(debug_assertions)))]
#[tauri::command]
pub async fn add_subtitle_pairing_sources<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    extras: State<'_, SubtitleStudioExtras>,
    dropped: State<'_, crate::commands::archive::ArchiveDropState>,
    rar_state: State<'_, crate::commands::archive::ReleaseRarTools>,
    drop_id: Option<u32>,
) -> Result<(), AppError> {
    let paths = match drop_id {
        Some(id) => dropped.take(id).ok_or_else(|| err_invalid("Dosyaları yeniden bırakın."))?,
        None => crate::commands::folder_picker::pick_pairing_sources(window, 500).await?,
    };
    let rar_tools = crate::commands::archive::rar_tools(&rar_state).ok();
    let (files, extracts) = tauri::async_runtime::spawn_blocking(move || {
        let mut files = Vec::new();
        let mut extracts = Vec::new();
        let mut archives = std::collections::HashSet::new();
        let cancel = AtomicBool::new(false);
        for path in paths {
            if path.is_dir() {
                files.extend(collect_pairing_folder(&path)?);
                continue;
            }
            if !is_archive_ext(&path) && !path.file_name().and_then(|name| name.to_str())
                .is_some_and(crate::archive::media_rar::is_rar_name)
            {
                files.push(path);
                continue;
            }
            let zip = path.extension().and_then(|ext| ext.to_str())
                .is_some_and(|ext| ext.eq_ignore_ascii_case("zip"));
            let key = crate::archive::media_rar::archive_family_key(&path)
                .ok_or_else(|| err_invalid("Arşiv adı geçersiz."))?;
            if !archives.insert(key) {
                continue;
            }
            let source = path.parent().ok_or_else(|| err_invalid("Arşiv klasörü bulunamadı."))?;
            let name = path.file_name().and_then(|name| name.to_str())
                .ok_or_else(|| err_invalid("Arşiv adı geçersiz."))?;
            let temp_root = std::env::temp_dir().join("MediAsist-Pairing");
            fs::create_dir_all(&temp_root).map_err(|_| err_io("Geçici arşiv klasörü oluşturulamadı."))?;
            let folder = if zip {
                crate::archive::media_zip::import_zip_cancellable(source, name, &temp_root, &cancel)
                    .map_err(|error| err_io(&error))?.folder
            } else {
                let tools = rar_tools.as_deref()
                    .ok_or_else(|| err_invalid("RAR açmak için Bileşenler'den 7-Zip aracını doğrulayın."))?;
                crate::archive::media_rar::import_rar(tools, source, name, &temp_root, &cancel)
                    .map_err(|error| err_io(&error))?.folder
            };
            files.extend(collect_pairing_folder(&folder)?);
            extracts.push(folder);
        }
        let (videos, subtitles) = split_pairing_files(files);
        if videos.is_empty() && subtitles.is_empty() {
            return Err(err_invalid("Video veya altyazı dosyası bulunamadı."));
        }
        Ok::<_, AppError>((videos.into_iter().chain(subtitles).collect::<Vec<_>>(), extracts))
    })
    .await
    .map_err(|_| err_io("Eşleştirme kaynakları okunamadı."))??;
    let mut selected = extras.pairing_files.lock().map_err(|_| err_io("Kaynaklar saklanamadı."))?;
    let selected = selected.get_or_insert_with(Vec::new);
    selected.extend(files);
    selected.sort();
    selected.dedup();
    extras.pairing_extracts.lock().map_err(|_| err_io("Geçici klasörler kaydedilemedi."))?.extend(extracts);
    Ok(())
}

#[cfg(windows)]
fn split_pairing_files(files: Vec<PathBuf>) -> (Vec<PathBuf>, Vec<PathBuf>) {
    use crate::subtitle::pairing::{SUB_EXTENSIONS, VIDEO_EXTENSIONS};
    let mut videos = Vec::new();
    let mut subtitles = Vec::new();
    for path in files {
        let ext = path.extension().and_then(|ext| ext.to_str())
            .map(|ext| format!(".{}", ext.to_ascii_lowercase())).unwrap_or_default();
        if VIDEO_EXTENSIONS.contains(&ext.as_str()) {
            videos.push(path);
        } else if SUB_EXTENSIONS.contains(&ext.as_str()) {
            subtitles.push(path);
        }
    }
    (videos, subtitles)
}

#[cfg(windows)]
struct PairingSources {
    videos: Vec<PathBuf>,
    subtitles: Vec<PathBuf>,
    labels: std::collections::HashMap<PathBuf, String>,
}

#[cfg(windows)]
impl PairingSources {
    fn new(files: Vec<PathBuf>) -> Self {
        use crate::subtitle::pairing::episode_tuple;
        let (mut videos, mut subtitles) = split_pairing_files(files);
        for paths in [&mut videos, &mut subtitles] {
            paths.sort_by_cached_key(|path| (episode_tuple(path).is_none(), episode_tuple(path), path.clone()));
        }
        let paths: Vec<_> = videos.iter().chain(&subtitles).collect();
        let mut counts = std::collections::HashMap::new();
        for path in &paths {
            *counts.entry(path.file_name().unwrap_or_default().to_string_lossy().to_lowercase()).or_insert(0) += 1;
        }
        let labels = paths.into_iter().map(|path| {
            let name = path.file_name().unwrap_or_default().to_string_lossy();
            let label = if counts[&name.to_lowercase()] == 1 { name.into_owned() } else { path.display().to_string() };
            (path.clone(), label)
        }).collect();
        Self { videos, subtitles, labels }
    }

    fn plan(
        &self,
        manual: Option<std::collections::HashMap<String, String>>,
        language: bool,
        rename_video: bool,
        forced: bool,
        sdh: bool,
    ) -> Vec<crate::subtitle::pairing::PairingRow> {
        let manual = manual.map(|map| {
            let videos: std::collections::HashMap<_, _> = self.videos.iter()
                .map(|path| (self.labels[path].as_str(), path.to_string_lossy().into_owned())).collect();
            self.subtitles.iter().filter_map(|path| {
                let video = videos.get(map.get(&self.labels[path])?.as_str())?;
                Some((path.to_string_lossy().into_owned(), video.clone()))
            }).collect()
        });
        crate::subtitle::plan_subtitle_pairing(
            &self.videos, &self.subtitles, manual.as_ref(), language, rename_video, Some(forced), Some(sdh),
        )
    }
}

#[cfg(windows)]
fn pairing_episode(path: &Path) -> Option<String> {
    crate::subtitle::pairing::episode_tuple(path).map(|(season, first, last)| {
        if first == last { format!("S{season:02}E{first:02}") }
        else { format!("S{season:02}E{first:02}–E{last:02}") }
    })
}

#[cfg(windows)]
fn pairing_disk_root(paths: impl Iterator<Item = PathBuf>) -> Option<PathBuf> {
    let mut paths = paths;
    let mut root = paths.next()?.parent()?.to_path_buf();
    for path in paths {
        while !path.starts_with(&root) {
            if !root.pop() || root.as_os_str().is_empty() {
                return None;
            }
        }
    }
    root.has_root().then_some(root)
}

#[cfg(windows)]
#[allow(clippy::too_many_arguments)]
#[tauri::command]
pub async fn preview_selected_subtitle_pairing<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    extras: State<'_, SubtitleStudioExtras>,
    pick_new_folder: bool,
    preserve_language: bool,
    preserve_forced: bool,
    preserve_sdh: bool,
    rename_video: bool,
    manual_overrides: Option<std::collections::HashMap<String, String>>,
    clear_sources: Option<bool>,
) -> Result<SubtitlePairingPreviewDto, AppError> {
    if clear_sources == Some(true) {
        *extras.pairing_files.lock().map_err(|_| err_io("Kaynaklar temizlenemedi."))? = Some(Vec::new());
        *extras.pairing_folder.lock().map_err(|_| err_io("Kaynak klasörü temizlenemedi."))? = None;
    }
    let selected = extras.pairing_files.lock().map_err(|_| err_io("Kaynaklar okunamadı."))?.clone();
    let existing = extras.pairing_folder.lock().map_err(|_| err_io("Kaynak klasörü okunamadı."))?.clone();
    let replacing = pick_new_folder || (selected.is_none() && existing.is_none());
    let folder = if replacing {
        Some(crate::commands::folder_picker::pick_folder(window).await?)
    } else {
        existing
    };
    let scan_folder = folder.clone();
    let preview = tauri::async_runtime::spawn_blocking(move || {
        let files = match selected.filter(|_| !replacing) {
            Some(files) => files,
            None => collect_pairing_folder(scan_folder.as_deref().ok_or_else(|| err_invalid("Kaynak klasörü seçin."))?)?,
        };
        let sources = PairingSources::new(files);
        let planned = sources.plan(manual_overrides, preserve_language, rename_video, preserve_forced, preserve_sdh);
        let ready_moves = planned.iter().filter(|row| !row.blocked && row.jobs.iter()
            .any(|(source, target)| !source.eq_ignore_ascii_case(target))).count();
        let mut paired = std::collections::HashSet::new();
        let mut rows: Vec<_> = planned.into_iter().map(|row| {
            let path = Path::new(&row.source);
            let video_name = row.video.as_deref().map(|video| {
                let video = Path::new(video);
                paired.insert(video.to_path_buf());
                sources.labels[video].clone()
            });
            SubtitlePairingRowDto {
                source_name: sources.labels[path].clone(),
                episode: pairing_episode(path),
                video_name,
                target_name: row.target.as_deref().and_then(|target| Path::new(target).file_name())
                    .map(|name| name.to_string_lossy().into_owned()),
                state: row.state,
                blocked: row.blocked,
            }
        }).collect();
        rows.extend(sources.videos.iter().filter(|video| !paired.contains(*video)).map(|video| SubtitlePairingRowDto {
            source_name: String::new(),
            episode: pairing_episode(video),
            video_name: Some(sources.labels[video].clone()),
            target_name: None,
            state: "Altyazı bulunamadı".into(),
            blocked: false,
        }));
        rows.sort_by(|a, b| (a.episode.is_none(), &a.episode).cmp(&(b.episode.is_none(), &b.episode)));
        let label = scan_folder.as_deref().and_then(Path::file_name)
            .map(|name| name.to_string_lossy().into_owned()).unwrap_or_else(|| "Seçili kaynaklar".into());
        let videos = sources.videos.iter().map(|video| sources.labels[video].clone()).collect();
        Ok::<_, AppError>((SubtitlePairingPreviewDto { folder: label, videos, rows, ready_moves }, sources))
    }).await.map_err(|_| err_io("Altyazı eşleştirme önizlemesi hazırlanamadı."))??;
    *extras.pairing_folder.lock().map_err(|_| err_io("Kaynak klasörü saklanamadı."))? = folder;
    *extras.pairing_files.lock().map_err(|_| err_io("Kaynaklar saklanamadı."))? =
        Some(preview.1.videos.into_iter().chain(preview.1.subtitles).collect());
    Ok(preview.0)
}

#[cfg(windows)]
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SubtitlePairingApplyResult {
    moved: usize,
    journals_left: usize,
    extracts_left: usize,
}

#[cfg(windows)]
pub(super) fn prune_empty_pairing_extract(folder: &Path) -> bool {
    use std::os::windows::fs::MetadataExt;
    // The tracked directory may have changed since extraction. Skip reparse points,
    // and only remove directories Windows confirms are empty.
    if !fs::symlink_metadata(folder).is_ok_and(|meta| meta.is_dir() && meta.file_attributes() & 0x400 == 0) {
        return !folder.exists();
    }
    if crate::file_safety::inspect_root(folder).is_err() {
        return false;
    }
    if let Ok(children) = fs::read_dir(folder) {
        for child in children.flatten() {
            if child.file_type().is_ok_and(|kind| kind.is_dir()) {
                prune_empty_pairing_extract(&child.path());
            }
        }
    }
    fs::remove_dir(folder).is_ok()
}

#[cfg(all(test, windows))]
#[test]
fn pairing_cleanup_prunes_nested_empty_directories_and_retains_files() {
    let root = std::env::temp_dir().join(format!("mediasist-pair-cleanup-{}", std::process::id()));
    let empty = root.join("season").join("empty");
    let occupied = root.join("season").join("occupied");
    fs::create_dir_all(&empty).unwrap();
    fs::create_dir_all(&occupied).unwrap();
    let subtitle = occupied.join("unmatched.srt");
    fs::write(&subtitle, b"unmatched").unwrap();
    assert!(!prune_empty_pairing_extract(&root));
    assert!(!empty.exists());
    assert_eq!(fs::read(&subtitle).unwrap(), b"unmatched");
    fs::remove_file(subtitle).unwrap();
    assert!(prune_empty_pairing_extract(&root));
    assert!(!root.exists());
}

#[cfg(windows)]
#[allow(clippy::too_many_arguments)]
#[tauri::command]
pub async fn apply_selected_subtitle_pairing(
    extras: State<'_, SubtitleStudioExtras>,
    rename_state: State<'_, crate::commands::naming::rename::DevelopmentRenameState>,
    preserve_language: bool,
    preserve_forced: bool,
    preserve_sdh: bool,
    rename_video: bool,
    manual_overrides: Option<std::collections::HashMap<String, String>>,
) -> Result<SubtitlePairingApplyResult, AppError> {
    let selected = extras.pairing_files.lock().map_err(|_| err_io("Kaynaklar okunamadı."))?
        .clone().ok_or_else(|| err_invalid("Önce kaynakları ekleyip eşleştirmeyi önizleyin."))?;
    let extracts = extras.pairing_extracts.lock().map_err(|_| err_io("Geçici klasörler okunamadı."))?.clone();
    let (root, result, updated, kept_extracts) = tauri::async_runtime::spawn_blocking(move || {
        let sources = PairingSources::new(selected.clone());
        let planned = sources.plan(manual_overrides, preserve_language, rename_video, preserve_forced, preserve_sdh);
        let jobs: std::collections::HashMap<PathBuf, PathBuf> = planned.into_iter()
            .filter(|row| !row.blocked).flat_map(|row| row.jobs)
            .filter(|(source, target)| !source.eq_ignore_ascii_case(target))
            .map(|(source, target)| (source.into(), target.into())).collect();
        if jobs.is_empty() {
            return Err(err_invalid("Uygulanacak engelsiz eşleştirme bulunamadı."));
        }
        let root = pairing_disk_root(jobs.iter().flat_map(|(source, target)| [source.clone(), target.clone()]))
            .ok_or_else(|| err_invalid("Eşleştirilecek video ve altyazı kaynakları aynı sürücüde olmalı."))?;
        let nanos = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default().as_nanos();
        let cancel = AtomicBool::new(false);
        let relative = |path: &Path| {
            path.strip_prefix(&root).ok().and_then(Path::to_str).map(str::to_owned)
                .ok_or_else(|| err_invalid("Geçersiz eşleştirme yolu."))
        };
        let journal_dir = jobs.values().filter_map(|target| target.parent()).min()
            .ok_or_else(|| err_invalid("Hedef klasörü bulunamadı."))?;
        let mut items = Vec::with_capacity(jobs.len());
        for (index, (src, dst)) in jobs.iter().enumerate() {
            let source = relative(src)?;
            let target = relative(dst)?;
            let mut file = open_existing_file(&root, &source)
                .map_err(|_| err_invalid("Kaynak dosya açılamadı."))?;
            let expected = file.fingerprint(&cancel)
                .map_err(|_| err_io("Kaynak dosya parmak izi okunamadı."))?;
            let id = format!("pair-{}-{nanos}-{index}", std::process::id());
            items.push(crate::naming::BatchItem {
                rename: crate::naming::RenameEntry { source, target },
                expected,
                journal: relative(&journal_dir.join(format!(".mediasist-move-{id}.jsonl")))?,
                rollback_journal: relative(&journal_dir.join(format!(".mediasist-rollback-{id}.jsonl")))?,
            });
        }
        crate::naming::execute_batch(&root, &items, &cancel)
            .map_err(|error| err_io(&format!("Eşleştirme uygulanamadı: {error:?}")))?;
        let updated = selected.into_iter().map(|source| jobs.get(&source).cloned().unwrap_or(source)).collect();
        let journals_left = items.iter().filter(|item| fs::remove_file(root.join(&item.journal)).is_err()).count();
        let kept_extracts: Vec<_> = extracts.into_iter()
            .filter(|folder| !prune_empty_pairing_extract(folder)).collect();
        let result = SubtitlePairingApplyResult {
            moved: items.len(),
            journals_left,
            extracts_left: kept_extracts.len(),
        };
        Ok::<_, AppError>((root, result, updated, kept_extracts))
    }).await.map_err(|_| err_io("Eşleştirme işlemi yarıda kesildi."))??;
    rename_state.set_selected_root(root);
    *extras.pairing_files.lock().map_err(|_| err_io("Kaynaklar güncellenemedi."))? = Some(updated);
    *extras.pairing_extracts.lock().map_err(|_| err_io("Geçici klasörler güncellenemedi."))? = kept_extracts;
    Ok(result)
}

#[cfg(windows)]
#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct BatchInsertSrtResultDto {
    pub folder: String,
    pub updated_count: usize,
    pub skipped_count: usize,
    pub files: Vec<String>,
}

#[cfg(windows)]
#[tauri::command]
pub async fn batch_insert_text_to_selected_srts<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    text: String,
    position: String,
    start_ms: Option<i64>,
    end_ms: Option<i64>,
    in_place: bool,
) -> Result<BatchInsertSrtResultDto, AppError> {
    let trimmed = text.trim().to_owned();
    if trimmed.is_empty() {
        return Err(err_invalid("Eklenecek metin boş olamaz."));
    }
    if position == "custom" {
        let s = start_ms.unwrap_or(-1);
        let e = end_ms.unwrap_or(-1);
        if s < 0 || e <= s {
            return Err(err_invalid("Özel zaman aralığı geçersiz (bitiş başlangıçtan büyük olmalı)."));
        }
    }
    let folder = crate::commands::folder_picker::pick_folder(window).await?;
    tauri::async_runtime::spawn_blocking(move || {
        let (root, _) = crate::file_safety::inspect_root(&folder)
            .map_err(|_| err_invalid("Seçilen klasör doğrulanamadı."))?;
        let entries = fs::read_dir(&root).map_err(|e| err_io(&format!("Klasör okunamadı: {e}")))?;
        let mut srts: Vec<PathBuf> = entries
            .flatten()
            .map(|e| e.path())
            .filter(|p| {
                p.is_file()
                    && p.extension()
                        .and_then(|e| e.to_str())
                        .map(|e| e.eq_ignore_ascii_case("srt"))
                        .unwrap_or(false)
            })
            .collect();
        srts.sort();
        if srts.is_empty() {
            return Err(err_invalid("Seçilen klasörde .srt dosyası bulunamadı."));
        }
        let mut updated_files = Vec::new();
        let mut skipped = 0usize;
        let cancel = AtomicBool::new(false);
        for path in srts {
            let Ok(raw) = fs::read(&path) else {
                skipped += 1;
                continue;
            };
            let Ok((mut cues, _enc)) = parse_srt_bytes(&raw) else {
                skipped += 1;
                continue;
            };
            let (ins_start, ins_end) = match position.as_str() {
                "end" => {
                    let last_end = cues.iter().map(|c| c.end).max().unwrap_or(0);
                    (last_end + 500, last_end + 4500)
                }
                "custom" => (start_ms.unwrap_or(0), end_ms.unwrap_or(3000)),
                _ => {
                    let first_start = cues.iter().map(|c| c.start).min().unwrap_or(4000);
                    let e = if first_start > 600 {
                        first_start.saturating_sub(100).min(3000)
                    } else {
                        3000
                    };
                    (0, e.max(500))
                }
            };
            cues.push(Cue {
                start: ins_start,
                end: ins_end,
                text: trimmed.clone(),
            });
            cues.sort_by_key(|c| (c.start, c.end));
            let written_name = if in_place {
                let Ok(bytes) = crate::subtitle::srt_bytes_utf8_bom(&cues) else {
                    skipped += 1;
                    continue;
                };
                let Some(fname) = path.file_name().and_then(|n| n.to_str()) else {
                    skipped += 1;
                    continue;
                };
                let backup_name = format!("{fname}.bak");
                if !root.join(&backup_name).exists() {
                    let _ = fs::write(root.join(&backup_name), &raw);
                }
                if crate::file_safety::replace_owned_bytes(&root, fname, &bytes, &cancel).is_err() {
                    skipped += 1;
                    continue;
                }
                fname.to_owned()
            } else {
                match save_srt_versioned(&path, &raw, &cues) {
                    Ok(out) => out
                        .file_name()
                        .map(|n| n.to_string_lossy().into_owned())
                        .unwrap_or_default(),
                    Err(_) => {
                        skipped += 1;
                        continue;
                    }
                }
            };
            updated_files.push(written_name);
        }
        Ok(BatchInsertSrtResultDto {
            folder: root
                .file_name()
                .map(|n| n.to_string_lossy().into_owned())
                .unwrap_or_else(|| root.to_string_lossy().into_owned()),
            updated_count: updated_files.len(),
            skipped_count: skipped,
            files: updated_files,
        })
    })
    .await
    .map_err(|_| err_io("Toplu SRT metin ekleme işlemi yarıda kesildi."))?
}

#[cfg(windows)]
#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct StudioDraftSessionDto {
    pub source_name: String,
    pub expected_sha256: String,
    pub selected_index: usize,
    pub cues: Vec<Cue>,
    pub proposals: Vec<crate::subtitle::NativeTurkishProposal>,
}

#[cfg(windows)]
#[tauri::command]
pub async fn save_studio_draft_session<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    draft: StudioDraftSessionDto,
) -> Result<String, AppError> {
    let stem = Path::new(&draft.source_name)
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("Altyazi");
    let default_name = format!("{stem}.inceleme.json");
    let save_path =
        crate::commands::folder_picker::pick_save_path(window, "json", &default_name).await?;
    tauri::async_runtime::spawn_blocking(move || {
        let payload = serde_json::json!({
            "kind": "mediasist_studio_taslak",
            "version": 1,
            "savedAt": chrono::Local::now().format("%Y-%m-%dT%H:%M:%S").to_string(),
            "sourceName": draft.source_name,
            "expectedSha256": draft.expected_sha256,
            "selectedIndex": draft.selected_index,
            "cues": draft.cues,
            "proposals": draft.proposals,
        });
        let bytes = serde_json::to_vec_pretty(&payload)
            .map_err(|e| err_io(&format!("Taslak hazırlanamadı: {e}")))?;
        let parent = save_path.parent().unwrap_or_else(|| Path::new("."));
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let temp = parent.join(format!(".taslak-{nanos:x}.tmp"));
        let write_res = (|| -> Result<(), String> {
            crate::subtitle::model::exclusive_write_fsync(&temp, &bytes)
                .map_err(|e| e.to_string())?;
            fs::rename(&temp, &save_path).map_err(|e| e.to_string())
        })();
        let _ = fs::remove_file(&temp);
        write_res.map_err(|m| err_io(&format!("Taslak kaydedilemedi: {m}")))?;
        Ok(save_path
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or(&default_name)
            .to_owned())
    })
    .await
    .map_err(|_| err_io("Taslak oturum kaydedilemedi."))?
}

#[cfg(windows)]
#[tauri::command]
pub async fn load_studio_draft_session<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    current_sha256: Option<String>,
) -> Result<StudioDraftSessionDto, AppError> {
    let picked = crate::commands::folder_picker::pick_file(window).await?;
    tauri::async_runtime::spawn_blocking(move || {
        let raw = fs::read_to_string(&picked)
            .map_err(|_| err_invalid("Seçilen taslak oturum dosyası okunamadı."))?;
        let stripped = raw.strip_prefix('\u{feff}').unwrap_or(&raw);
        let val: serde_json::Value = serde_json::from_str(stripped)
            .map_err(|_| err_invalid("Geçersiz JSON inceleme/taslak oturumu."))?;
        if val["kind"].as_str() != Some("mediasist_studio_taslak")
            || val["version"].as_u64() != Some(1)
        {
            return Err(err_invalid("Bu dosya geçerli bir Stüdyo taslak oturumu değil."));
        }
        let expected_sha256 = val["expectedSha256"]
            .as_str()
            .ok_or_else(|| err_invalid("Taslak kaynak özeti eksik."))?
            .to_owned();
        if let Some(ref cur) = current_sha256
            && cur != "synthetic-10k"
            && cur != &expected_sha256
        {
            return Err(err_invalid(
                "Açık olan SRT dosyasının özeti bu taslakla eşleşmiyor; önce ilgili kaynak SRT'yi açın.",
            ));
        }
        let cues: Vec<Cue> = serde_json::from_value(val["cues"].clone())
            .map_err(|_| err_invalid("Taslak altyazı satırları bozuk."))?;
        crate::subtitle::validate_cues(&cues).map_err(|m| err_invalid(&m))?;
        let proposals: Vec<crate::subtitle::NativeTurkishProposal> =
            serde_json::from_value(val.get("proposals").cloned().unwrap_or_else(|| serde_json::json!([])))
                .unwrap_or_default();
        let selected_index = val["selectedIndex"]
            .as_u64()
            .map(|v| (v as usize).min(cues.len().saturating_sub(1)))
            .unwrap_or(0);
        let source_name = val["sourceName"]
            .as_str()
            .unwrap_or("taslak.srt")
            .to_owned();
        Ok(StudioDraftSessionDto {
            source_name,
            expected_sha256,
            selected_index,
            cues,
            proposals,
        })
    })
    .await
    .map_err(|_| err_io("Taslak oturum yüklenemedi."))?
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct SeasonSubtitleBatchResult {
    processed: usize,
    modified: usize,
    failed: usize,
    summary: String,
}

#[tauri::command]
pub async fn batch_process_season_subtitles<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    mode: String,
    offset_ms: Option<i64>,
    source_fps: Option<f64>,
    target_fps: Option<f64>,
) -> Result<SeasonSubtitleBatchResult, AppError> {
    if !matches!(mode.as_str(), "utf8" | "tdk" | "shift" | "fps") {
        return Err(err_invalid("Geçersiz toplu altyazı işlem türü."));
    }
    if mode == "fps" {
        let s = source_fps.unwrap_or(0.0);
        let t = target_fps.unwrap_or(0.0);
        if s <= 0.0 || t <= 0.0 || !s.is_finite() || !t.is_finite() {
            return Err(err_invalid("Geçerli kaynak ve hedef FPS değerleri girin."));
        }
    }
    let folder = super::folder_picker::pick_folder(window).await?;
    tauri::async_runtime::spawn_blocking(move || {
        fn collect_srts(dir: &Path, depth: usize, out: &mut Vec<PathBuf>) {
            if depth == 0 {
                return;
            }
            let Ok(entries) = fs::read_dir(dir) else {
                return;
            };
            for entry in entries.flatten() {
                let path = entry.path();
                if path.is_dir() {
                    collect_srts(&path, depth - 1, out);
                } else if path.is_file()
                    && path.extension().and_then(|e| e.to_str()).is_some_and(|e| e.eq_ignore_ascii_case("srt"))
                {
                    out.push(path);
                }
            }
        }
        let mut srt_paths = Vec::new();
        collect_srts(&folder, 3, &mut srt_paths);
        srt_paths.sort();
        if srt_paths.is_empty() {
            return Err(err_invalid("Seçilen klasörde .srt altyazı dosyası bulunamadı."));
        }
        let mut processed = 0usize;
        let mut modified = 0usize;
        let mut failed = 0usize;
        for path in srt_paths {
            let Ok(raw) = fs::read(&path) else {
                failed += 1;
                continue;
            };
            let Ok((parsed_cues, encoding_kind)) = parse_srt_bytes_lenient(&raw) else {
                failed += 1;
                continue;
            };
            processed += 1;
            let stem = path.file_stem().and_then(|s| s.to_str()).unwrap_or("");
            let (next_cues, changed) = match mode.as_str() {
                "utf8" => {
                    let needs_convert = encoding_kind != crate::subtitle::SrtEncoding::Utf8;
                    (parsed_cues, needs_convert)
                }
                "tdk" => {
                    let report = crate::subtitle::turkish_dictionary::inspect_cues_turkish_dictionary(&parsed_cues, stem);
                    let auto_proposals: Vec<_> = report
                        .proposals
                        .into_iter()
                        .filter(|p| p.decision == "accept" && !p.replacement.is_empty())
                        .collect();
                    if auto_proposals.is_empty() {
                        (parsed_cues, false)
                    } else {
                        let fixed = crate::subtitle::turkish_dictionary::apply_accepted_turkish_proposals(
                            &parsed_cues,
                            &auto_proposals,
                        );
                        (fixed, true)
                    }
                }
                "shift" => {
                    let delta = offset_ms.unwrap_or(0);
                    if delta == 0 {
                        (parsed_cues, false)
                    } else {
                        let shifted = parsed_cues
                            .into_iter()
                            .map(|mut c| {
                                c.start = (c.start + delta).max(0);
                                c.end = (c.end + delta).max(c.start + 1);
                                c
                            })
                            .collect();
                        (shifted, true)
                    }
                }
                "fps" => {
                    let s = source_fps.unwrap_or(23.976).to_string();
                    let t = target_fps.unwrap_or(25.0).to_string();
                    match fps_convert(&parsed_cues, &s, &t) {
                        Ok(converted) => (converted, true),
                        Err(_) => {
                            failed += 1;
                            continue;
                        }
                    }
                }
                _ => (parsed_cues, false),
            };
            if !changed {
                continue;
            }
            let Ok(rendered) = crate::subtitle::render_srt_text(&next_cues, "\r\n") else {
                failed += 1;
                continue;
            };
            let tmp_path = path.with_extension("srt.mediasist.tmp");
            if fs::write(&tmp_path, rendered.as_bytes()).is_ok() && fs::rename(&tmp_path, &path).is_ok() {
                modified += 1;
            } else {
                let _ = fs::remove_file(&tmp_path);
                failed += 1;
            }
        }
        let op_label = match mode.as_str() {
            "utf8" => "UTF-8 dönüşümü",
            "tdk" => "TDK/yazım düzeltmesi",
            "shift" => "Zaman kaydırma",
            "fps" => "FPS dönüşümü",
            _ => "Toplu işlem",
        };
        let summary = format!("{op_label} tamamlandı · {processed} dosya tarandı, {modified} dosya güncellendi{}.",
            if failed > 0 { format!(", {failed} hata") } else { String::new() });
        Ok(SeasonSubtitleBatchResult { processed, modified, failed, summary })
    })
    .await
    .map_err(|_| err_io("Sezonluk toplu altyazı işlemi yarıda kesildi."))?
}

#[cfg(all(test, windows))]
mod real_studio_tests {
    use super::*;
    use crate::file_safety::tests::TestDirectory;

    #[test]
    #[ignore = "runs 5-minute real FFmpeg mux + VAD auto-sync + Word COM"]
    fn real_ffmpeg_batch_auto_sync_and_video_preview_and_word_diag_work_without_mutating_sources() {
        let Some(ffmpeg_dir) = crate::video_preview::discover_verified_tool_folder("ffmpeg", None) else {
            panic!("Expected verified FFmpeg 9.0.2 on host");
        };
        let dir = TestDirectory::new();
        let video_path = dir.0.join("Deneme.S01E01.mkv");
        let sub_path = dir.0.join("Deneme.S01E01.tr.srt");

        // Build 65 dialogue cues spanning ~5m20s and write fast 16 kHz WAV PCM directly in Rust (<10ms)
        let mut true_cues = Vec::new();
        let mut cursor_ms = 4_000_i64;
        for idx in 0..65_i64 {
            let gap = 2_400 + ((idx * 137) % 2_000);
            let dur = 1_200 + ((idx * 89) % 1_100);
            cursor_ms += gap;
            let s = cursor_ms;
            let e = cursor_ms + dur;
            true_cues.push(Cue {
                start: s,
                end: e,
                text: format!("Satır {}", idx + 1),
            });
            cursor_ms = e;
        }
        let total_ms = (cursor_ms + 8_000) as usize;
        let total_sec = total_ms as f64 / 1000.0;
        let sample_rate = 16_000_u32;
        let total_samples = total_ms * 16;
        let mut pcm = vec![0i16; total_samples];
        let mut lfsr = 0xACE1_u32;
        for s in &mut pcm {
            lfsr = (lfsr >> 1) ^ (-(lfsr as i32 & 1) as u32 & 0xB400);
            *s = ((lfsr & 0xFF) as i16 - 128) * 2;
        }
        for cue in &true_cues {
            let s0 = (cue.start as usize) * 16;
            let s1 = ((cue.end as usize) * 16).min(total_samples);
            for (i, slot) in pcm[s0..s1].iter_mut().enumerate() {
                let t = (s0 + i) as f64 / sample_rate as f64;
                *slot = ((std::f64::consts::TAU * 440.0 * t).sin() * 8000.0
                    + (std::f64::consts::TAU * 920.0 * t).sin() * 4500.0) as i16;
            }
        }
        let wav_path = dir.0.join("temp_voice.wav");
        let data_bytes = (total_samples * 2) as u32;
        let mut wav = Vec::with_capacity(44 + data_bytes as usize);
        wav.extend_from_slice(b"RIFF");
        wav.extend_from_slice(&(36 + data_bytes).to_le_bytes());
        wav.extend_from_slice(b"WAVEfmt ");
        wav.extend_from_slice(&16u32.to_le_bytes());
        wav.extend_from_slice(&1u16.to_le_bytes());
        wav.extend_from_slice(&1u16.to_le_bytes());
        wav.extend_from_slice(&sample_rate.to_le_bytes());
        wav.extend_from_slice(&(sample_rate * 2).to_le_bytes());
        wav.extend_from_slice(&2u16.to_le_bytes());
        wav.extend_from_slice(&16u16.to_le_bytes());
        wav.extend_from_slice(b"data");
        wav.extend_from_slice(&data_bytes.to_le_bytes());
        for sample in &pcm {
            wav.extend_from_slice(&sample.to_le_bytes());
        }
        fs::write(&wav_path, &wav).unwrap();

        let status = std::process::Command::new(ffmpeg_dir.join("ffmpeg.exe"))
            .args([
                "-nostdin",
                "-y",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                &format!("color=c=navy:s=160x90:r=2:d={total_sec:.1}"),
                "-i",
            ])
            .arg(&wav_path)
            .args([
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "38",
                "-c:a",
                "aac",
                "-b:a",
                "64k",
            ])
            .arg(&video_path)
            .status()
            .expect("spawn ffmpeg fixture generator");
        let _ = fs::remove_file(&wav_path);
        assert!(status.success(), "ffmpeg failed generating test mkv");

        // Write subtitle shifted by +3500 ms
        let shifted_cues: Vec<Cue> = true_cues
            .iter()
            .map(|c| Cue {
                start: c.start + 3500,
                end: c.end + 3500,
                text: c.text.clone(),
            })
            .collect();
        let srt_bytes = crate::subtitle::srt_bytes_utf8_bom(&shifted_cues).unwrap();
        fs::write(&sub_path, &srt_bytes).unwrap();

        let orig_video_sha = sha256_bytes(&fs::read(&video_path).unwrap());
        let orig_sub_sha = sha256_bytes(&fs::read(&sub_path).unwrap());

        // 1. Real video preview transcode/remux for MKV
        let preview_state = crate::video_preview::StudioVideoPreviewState::default();
        let preview =
            crate::video_preview::prepare_video_preview(&preview_state, &video_path, Some(&ffmpeg_dir))
                .expect("prepare_video_preview succeeds on real MKV");
        assert!(preview.url.starts_with("http://mediapreview.localhost/"));
        assert!(preview.transcoded);
        assert!(preview.duration_ms > 300_000);

        // 2. Real batch auto-sync staging + publishing
        let cancel = AtomicBool::new(false);
        let (report, staged) =
            run_batch_auto_sync_in_folder(&dir.0, &ffmpeg_dir, &cancel).expect("batch auto-sync succeeds");
        assert_eq!(report.ready_count, 1, "report: {report:?}");
        let offset = report.items[0].offset_ms.expect("offset recovered");
        assert!(
            (offset - (-3500)).abs() <= 150,
            "expected ~ -3500 ms offset on real FFmpeg audio, got {offset} ms"
        );
        assert!(dir.0.join("Deneme.S01E01.tr.MediAsist.oneri.srt").is_file());

        let published = publish_staged_batch_auto_sync(staged).expect("publish succeeds");
        assert_eq!(published, vec!["Deneme.S01E01.tr.MediAsist.senkron.v1.srt"]);
        assert!(dir.0.join("Deneme.S01E01.tr.MediAsist.senkron.v1.srt").is_file());
        assert!(!dir.0.join("Deneme.S01E01.tr.MediAsist.oneri.srt").exists());

        // 3. Verify original MKV and SRT are 100% untouched byte-for-byte
        assert_eq!(sha256_bytes(&fs::read(&video_path).unwrap()), orig_video_sha);
        assert_eq!(sha256_bytes(&fs::read(&sub_path).unwrap()), orig_sub_sha);

        // 4. Optional Word COM diagnosis runs cleanly without crashing regardless of Word installation
        let word_diag = crate::subtitle::word_com::diagnose_word_com(&cancel);
        assert!(!word_diag.status.is_empty());
    }
}

#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct OpenSubtitlesResultDto {
    pub file_id: i64,
    pub file_name: String,
    pub language: String,
    pub release: String,
    pub download_count: i64,
    pub fps: f64,
    pub hearing_impaired: bool,
}

#[tauri::command]
pub async fn search_opensubtitles<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    query: String,
    language: String,
    tmdb_id: Option<u64>,
    media_type: Option<String>,
    season_number: Option<u32>,
    episode_number: Option<u32>,
) -> Result<Vec<OpenSubtitlesResultDto>, AppError> {
    let trimmed = query.trim().to_owned();
    if trimmed.is_empty() && tmdb_id.is_none() {
        return Err(err_invalid("Arama için bir yapım veya dosya adı girin."));
    }
    let api_key = crate::commands::release_preferences::load_stored_service_key(
        &app,
        crate::commands::release_preferences::ServiceKey::Opensubtitles,
    )
    .ok_or_else(|| err_invalid("Önce Ayarlar → Servis Anahtarları bölümünden OpenSubtitles anahtarını kaydedin."))?;
    let lang = match language.trim().to_ascii_lowercase().as_str() {
        "en" | "eng" => "en",
        "de" | "ger" => "de",
        "fr" | "fre" => "fr",
        "es" | "spa" => "es",
        _ => "tr",
    };
    let is_tv = media_type
        .as_deref()
        .is_some_and(|m| m.eq_ignore_ascii_case("tv"))
        || season_number.is_some()
        || episode_number.is_some();
    let encoded_query = crate::winhttp::url_encode_component(&trimmed);
    let fallback_url = match (season_number, episode_number) {
        (Some(s), Some(e)) => format!(
            "https://api.opensubtitles.com/api/v1/subtitles?query={encoded_query}&season_number={s}&episode_number={e}&languages={lang}&order_by=download_count&order_direction=desc"
        ),
        _ => format!(
            "https://api.opensubtitles.com/api/v1/subtitles?query={encoded_query}&languages={lang}&order_by=download_count&order_direction=desc"
        ),
    };
    let primary_url = if let Some(id) = tmdb_id {
        if is_tv {
            match (season_number, episode_number) {
                (Some(s), Some(e)) => format!(
                    "https://api.opensubtitles.com/api/v1/subtitles?parent_tmdb_id={id}&season_number={s}&episode_number={e}&languages={lang}&order_by=download_count&order_direction=desc"
                ),
                (Some(s), None) => format!(
                    "https://api.opensubtitles.com/api/v1/subtitles?parent_tmdb_id={id}&season_number={s}&languages={lang}&order_by=download_count&order_direction=desc"
                ),
                _ => format!(
                    "https://api.opensubtitles.com/api/v1/subtitles?parent_tmdb_id={id}&languages={lang}&order_by=download_count&order_direction=desc"
                ),
            }
        } else {
            format!(
                "https://api.opensubtitles.com/api/v1/subtitles?tmdb_id={id}&languages={lang}&order_by=download_count&order_direction=desc"
            )
        }
    } else {
        fallback_url.clone()
    };
    let used_tmdb_id = tmdb_id.is_some();
    tauri::async_runtime::spawn_blocking(move || {
        let headers = [
            ("Api-Key", api_key.as_str()),
            ("User-Agent", "MediAsist v0.1.2"),
            ("Accept", "application/json"),
        ];
        let mut resp = crate::winhttp::https_get(
            &primary_url,
            &["api.opensubtitles.com"],
            &headers,
            12_000,
            2 * 1024 * 1024,
        )
        .map_err(|_| err_io("OpenSubtitles araması başarısız oldu."))?;
        if matches!(resp.status, 401 | 403) {
            return Err(err_invalid("OpenSubtitles API anahtarı geçersiz veya yetkisiz."));
        }
        if resp.status != 200 {
            return Err(err_io(&format!("OpenSubtitles HTTP {} döndürdü.", resp.status)));
        }
        let mut parsed: serde_json::Value = serde_json::from_slice(&resp.body)
            .map_err(|_| err_io("OpenSubtitles yanıtı okunamadı."))?;
        if used_tmdb_id
            && !trimmed.is_empty()
            && parsed["data"].as_array().is_some_and(|arr| arr.is_empty())
        {
            if let Ok(fb_resp) = crate::winhttp::https_get(
                &fallback_url,
                &["api.opensubtitles.com"],
                &headers,
                12_000,
                2 * 1024 * 1024,
            ) && fb_resp.status == 200
            {
                if let Ok(fb_json) = serde_json::from_slice::<serde_json::Value>(&fb_resp.body) {
                    resp = fb_resp;
                    let _ = resp.status;
                    parsed = fb_json;
                }
            }
        }
        let normalize_title = |s: &str| -> String {
            s.to_ascii_lowercase()
                .split(|c: char| !c.is_alphanumeric())
                .filter(|t| !t.is_empty())
                .collect::<Vec<_>>()
                .join(" ")
        };
        let stripped_query = {
            let mut s = trimmed.clone();
            // Strip trailing SxxEyy or (YYYY) / YYYY so title matching is exact.
            if let Some(idx) = s.rfind('(') {
                if s[idx..].trim_end().ends_with(')') && s[idx + 1..idx + 5.min(s.len() - idx - 1)].chars().all(|c| c.is_ascii_digit()) {
                    s = s[..idx].trim().to_owned();
                }
            }
            let parts: Vec<&str> = s.split_whitespace().collect();
            if parts.len() > 1 {
                if let Some(last) = parts.last() {
                    if last.len() == 4 && last.chars().all(|c| c.is_ascii_digit()) && (last.starts_with("19") || last.starts_with("20")) {
                        s = parts[..parts.len() - 1].join(" ");
                    }
                }
            }
            s
        };
        let target_norm = normalize_title(&stripped_query);
        let requested_year: Option<i64> = trimmed
            .split(|c: char| !c.is_ascii_digit())
            .filter(|t| t.len() == 4 && (t.starts_with("19") || t.starts_with("20")))
            .last()
            .and_then(|y| y.parse().ok());
        let query_tokens: Vec<String> = target_norm
            .split(' ')
            .filter(|t| !t.is_empty())
            .map(str::to_owned)
            .collect();
        let mut exact_tmdb_hits: Vec<((i32, i64), OpenSubtitlesResultDto)> = Vec::new();
        let mut strict_title_hits: Vec<((i32, i64), OpenSubtitlesResultDto)> = Vec::new();
        if let Some(items) = parsed["data"].as_array() {
            for item in items {
                let attrs = &item["attributes"];
                let Some(file) = attrs["files"].as_array().and_then(|arr| arr.first()) else {
                    continue;
                };
                let Some(file_id) = file["file_id"].as_i64() else {
                    continue;
                };
                let file_name = file["file_name"]
                    .as_str()
                    .unwrap_or("altyazi.srt")
                    .to_owned();
                let raw_release = attrs["release"].as_str().unwrap_or("").trim();
                let fd = &attrs["feature_details"];
                let fd_tmdb_id = fd["tmdb_id"].as_u64();
                let fd_parent_tmdb_id = fd["parent_tmdb_id"].as_u64();
                let fd_title = fd["parent_title"]
                    .as_str()
                    .or_else(|| fd["title"].as_str())
                    .or_else(|| fd["movie_name"].as_str())
                    .unwrap_or("")
                    .trim();
                let fd_year = fd["year"].as_i64().filter(|y| *y > 1800);
                let fd_season = fd["season_number"].as_i64().filter(|s| *s > 0);
                let fd_episode = fd["episode_number"].as_i64().filter(|e| *e > 0);

                // For TV episode searches, enforce matching season & episode when reported.
                if let Some(req_s) = season_number {
                    if let Some(got_s) = fd_season {
                        if got_s != req_s as i64 {
                            continue;
                        }
                    }
                }
                if let Some(req_e) = episode_number {
                    if let Some(got_e) = fd_episode {
                        if got_e != req_e as i64 {
                            continue;
                        }
                    }
                }

                let tmdb_matches = match tmdb_id {
                    Some(req_id) => {
                        if is_tv {
                            fd_parent_tmdb_id == Some(req_id) || fd_tmdb_id == Some(req_id)
                        } else {
                            fd_tmdb_id == Some(req_id)
                        }
                    }
                    None => false,
                };
                let fd_norm = normalize_title(fd_title);
                let year_ok = match (requested_year, fd_year) {
                    (Some(ry), Some(fy)) if !is_tv => (ry - fy).abs() <= 1,
                    _ => true,
                };
                let title_matches = !target_norm.is_empty()
                    && !fd_norm.is_empty()
                    && fd_norm == target_norm
                    && year_ok;

                // Never include unrelated titles from fuzzy fallback queries.
                if !tmdb_matches && !title_matches {
                    continue;
                }

                let mut label_parts: Vec<String> = Vec::new();
                if !fd_title.is_empty() {
                    if let (Some(s), Some(e)) = (fd_season, fd_episode) {
                        label_parts.push(format!("{fd_title} S{s:02}E{e:02}"));
                    } else if let Some(y) = fd_year {
                        label_parts.push(format!("{fd_title} ({y})"));
                    } else {
                        label_parts.push(fd_title.to_owned());
                    }
                }
                let looks_like_comment = raw_release.to_lowercase().contains("çevir")
                    || raw_release.to_lowercase().contains("iyi seyir")
                    || raw_release.to_lowercase().contains("teşekkür")
                    || raw_release.contains("!!!");
                if !raw_release.is_empty() && !looks_like_comment && raw_release.len() <= 90 {
                    if label_parts.is_empty()
                        || !label_parts[0].to_ascii_lowercase().contains(&raw_release.to_ascii_lowercase())
                    {
                        label_parts.push(raw_release.to_owned());
                    }
                }
                let release = if label_parts.is_empty() {
                    file_name.clone()
                } else {
                    label_parts.join(" · ")
                };
                let haystack = format!("{fd_title} {file_name} {raw_release}").to_ascii_lowercase();
                let matched_tokens = query_tokens
                    .iter()
                    .filter(|t| haystack.contains(t.as_str()))
                    .count() as i32;
                let exact_bonus = if tmdb_matches { 100 } else { 50 };
                let dl = attrs["download_count"].as_i64().unwrap_or(0);
                let entry = (
                    (exact_bonus + matched_tokens * 10, dl),
                    OpenSubtitlesResultDto {
                        file_id,
                        file_name,
                        language: attrs["language"].as_str().unwrap_or(lang).to_owned(),
                        release,
                        download_count: dl,
                        fps: attrs["fps"].as_f64().unwrap_or(0.0),
                        hearing_impaired: attrs["hearing_impaired"].as_bool().unwrap_or(false),
                    },
                );
                if tmdb_matches {
                    exact_tmdb_hits.push(entry);
                } else {
                    strict_title_hits.push(entry);
                }
            }
        }
        let mut scored = if !exact_tmdb_hits.is_empty() {
            exact_tmdb_hits
        } else {
            strict_title_hits
        };
        scored.sort_by(|a, b| b.0.cmp(&a.0));
        let results: Vec<OpenSubtitlesResultDto> = scored.into_iter().take(30).map(|(_, r)| r).collect();
        Ok(results)
    })
    .await
    .map_err(|_| err_io("OpenSubtitles araması tamamlanamadı."))?
}

#[tauri::command]
pub async fn download_opensubtitles_subtitle<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    window: tauri::WebviewWindow<R>,
    extras: State<'_, SubtitleStudioExtras>,
    file_id: i64,
    file_name: String,
    target_video_name: Option<String>,
) -> Result<String, AppError> {
    if file_id <= 0 {
        return Err(err_invalid("Geçersiz OpenSubtitles dosya kimliği."));
    }
    let api_key = crate::commands::release_preferences::load_stored_service_key(
        &app,
        crate::commands::release_preferences::ServiceKey::Opensubtitles,
    )
    .ok_or_else(|| err_invalid("Önce Ayarlar → Servis Anahtarları bölümünden OpenSubtitles anahtarını kaydedin."))?;
    let source_dir: Option<PathBuf> = {
        let temp_pairing_dir = std::env::temp_dir().join("MediAsist-Pairing");
        let guard = extras.pairing_files.lock().ok();
        guard.as_deref().and_then(|opt| opt.as_ref()).and_then(|files| {
            let valid_parent = |p: &PathBuf| -> Option<PathBuf> {
                let parent = p.parent()?;
                if !parent.is_dir() || parent.starts_with(&temp_pairing_dir) {
                    return None;
                }
                Some(parent.to_path_buf())
            };
            if let Some(ref name) = target_video_name {
                if let Some(dir) = files
                    .iter()
                    .find(|p| p.file_name().and_then(|n| n.to_str()) == Some(name.as_str()))
                    .and_then(valid_parent)
                {
                    return Some(dir);
                }
            }
            files.iter().find_map(valid_parent)
        })
    };
    let target_dir = match source_dir {
        Some(dir) => dir,
        None => crate::commands::folder_picker::pick_folder(window).await?,
    };
    let safe_name = file_name
        .chars()
        .map(|c| if matches!(c, '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*') || c.is_control() { '_' } else { c })
        .collect::<String>();
    let final_name = if safe_name.trim().is_empty() {
        format!("opensubtitles-{file_id}.srt")
    } else if safe_name.to_ascii_lowercase().ends_with(".srt") {
        safe_name
    } else {
        format!("{safe_name}.srt")
    };
    let dest_path = target_dir.join(&final_name);
    tauri::async_runtime::spawn_blocking(move || {
        let body = serde_json::to_vec(&serde_json::json!({ "file_id": file_id }))
            .map_err(|_| err_io("İstek hazırlanamadı."))?;
        let headers = [
            ("Api-Key", api_key.as_str()),
            ("User-Agent", "MediAsist v0.1.2"),
            ("Content-Type", "application/json"),
            ("Accept", "application/json"),
        ];
        let resp = crate::winhttp::https_post(
            "https://api.opensubtitles.com/api/v1/download",
            &["api.opensubtitles.com"],
            &headers,
            &body,
            12_000,
            1024 * 1024,
        )
        .map_err(|_| err_io("OpenSubtitles indirme bağlantısı alınamadı."))?;
        if matches!(resp.status, 401 | 403) {
            return Err(err_invalid("OpenSubtitles anahtarı geçersiz veya günlük indirme kotası doldu."));
        }
        if resp.status != 200 {
            return Err(err_io(&format!("OpenSubtitles HTTP {} döndürdü.", resp.status)));
        }
        let parsed: serde_json::Value = serde_json::from_slice(&resp.body)
            .map_err(|_| err_io("OpenSubtitles indirme yanıtı okunamadı."))?;
        let link = parsed["link"]
            .as_str()
            .ok_or_else(|| err_io("OpenSubtitles indirme bağlantısı bulunamadı."))?;
        let file_host = link
            .strip_prefix("https://")
            .and_then(|s| s.split('/').next())
            .filter(|h| h.ends_with("opensubtitles.com") || h.ends_with("opensubtitles.org"))
            .ok_or_else(|| err_io("Güvenilmeyen altyazı indirme sunucusu."))?;
        let dl_headers = [("User-Agent", "MediAsist v0.1.2")];
        let dl = crate::winhttp::https_get(link, &[file_host], &dl_headers, 15_000, 4 * 1024 * 1024)
            .map_err(|_| err_io("Altyazı dosyası indirilemedi."))?;
        if dl.status != 200 || dl.body.is_empty() {
            return Err(err_io("İndirilen altyazı dosyası boş veya geçersiz."));
        }
        std::fs::write(&dest_path, &dl.body)
            .map_err(|_| err_io("Altyazı dosyası hedef klasöre kaydedilemedi."))?;
        Ok(dest_path.to_string_lossy().into_owned())
    })
    .await
    .map_err(|_| err_io("Altyazı indirme tamamlanamadı."))?
}

#[derive(Debug, Clone, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct BatchOpenSubtitlesResultDto {
    pub downloaded: usize,
    pub skipped: usize,
    pub not_found: Vec<String>,
    pub errors: Vec<String>,
}

fn parse_video_search_target(file_name: &str) -> (String, Option<(u32, u32)>) {
    let stem = Path::new(file_name)
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or(file_name);
    let chars: Vec<char> = stem.chars().collect();
    let mut ep: Option<(usize, u32, u32)> = None;
    for i in 0..chars.len() {
        if chars[i].eq_ignore_ascii_case(&'s') {
            let mut j = i + 1;
            let s_start = j;
            while j < chars.len() && chars[j].is_ascii_digit() && j - s_start < 2 {
                j += 1;
            }
            if j > s_start && j < chars.len() && chars[j].eq_ignore_ascii_case(&'e') {
                let s_end = j;
                j += 1;
                let e_start = j;
                while j < chars.len() && chars[j].is_ascii_digit() && j - e_start < 3 {
                    j += 1;
                }
                if j > e_start {
                    let prev_ok = i == 0 || matches!(chars[i - 1], '.' | '_' | '-' | ' ' | '[' | '(');
                    let next_ok = j == chars.len() || matches!(chars[j], '.' | '_' | '-' | ' ' | ']' | ')');
                    if prev_ok && next_ok {
                        let s_str: String = chars[s_start..s_end].iter().collect();
                        let e_str: String = chars[e_start..j].iter().collect();
                        if let (Ok(s), Ok(e)) = (s_str.parse::<u32>(), e_str.parse::<u32>()) {
                            ep = Some((i, s, e));
                            break;
                        }
                    }
                }
            }
        }
    }
    if let Some((idx, season, episode)) = ep {
        let prefix: String = chars[..idx].iter().collect();
        let title = prefix
            .replace(['.', '_', '-'], " ")
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ");
        return (title, Some((season, episode)));
    }
    let clean = stem
        .replace(['.', '_'], " ")
        .split_whitespace()
        .take_while(|tok| {
            let lower = tok.to_ascii_lowercase();
            !matches!(
                lower.as_str(),
                "2160p" | "1080p" | "720p" | "480p" | "4k" | "uhd" | "webrip" | "web-dl"
                    | "bluray" | "bdrip" | "brrip" | "hdrip" | "hdtv" | "x264" | "x265" | "hevc"
            )
        })
        .collect::<Vec<_>>()
        .join(" ");
    (clean, None)
}

fn score_opensubtitles_item(
    video_lower: &str,
    release: &str,
    file_name: &str,
    hearing_impaired: bool,
    download_count: u64,
) -> (i32, u64) {
    let hay = format!("{} {}", release, file_name).to_ascii_lowercase();
    let mut score = 0i32;
    for tok in ["1080p", "720p", "2160p", "webrip", "web-dl", "bluray", "hdtv", "x265", "x264", "hevc", "psa", "ntb", "amzn", "nf", "yify", "rarbg"] {
        if video_lower.contains(tok) && hay.contains(tok) {
            score += 10;
        }
    }
    if !hearing_impaired {
        score += 3;
    }
    (score, download_count)
}

fn fetch_best_opensubtitles_file(
    api_key: &str,
    lang: &str,
    video_name: &str,
) -> Result<Option<(i64, String)>, AppError> {
    let (title, ep) = parse_video_search_target(video_name);
    if title.is_empty() {
        return Ok(None);
    }
    let encoded_title = crate::winhttp::url_encode_component(&title);
    let urls = if let Some((s, e)) = ep {
        let ep_tag = format!("{} S{s:02}E{e:02}", title);
        let encoded_ep = crate::winhttp::url_encode_component(&ep_tag);
        vec![
            format!("https://api.opensubtitles.com/api/v1/subtitles?query={encoded_title}&languages={lang}&season_number={s}&episode_number={e}&order_by=download_count&order_direction=desc"),
            format!("https://api.opensubtitles.com/api/v1/subtitles?query={encoded_ep}&languages={lang}&order_by=download_count&order_direction=desc"),
        ]
    } else {
        vec![format!("https://api.opensubtitles.com/api/v1/subtitles?query={encoded_title}&languages={lang}&order_by=download_count&order_direction=desc")]
    };
    let headers = [
        ("Api-Key", api_key),
        ("User-Agent", "MediAsist v0.1.2"),
        ("Accept", "application/json"),
    ];
    let video_lower = video_name.to_ascii_lowercase();
    for url in urls {
        let resp = crate::winhttp::https_get(
            &url,
            &["api.opensubtitles.com"],
            &headers,
            12_000,
            2 * 1024 * 1024,
        )
        .map_err(|_| err_io("OpenSubtitles araması yapılamadı."))?;
        if matches!(resp.status, 401 | 403) {
            return Err(err_invalid("OpenSubtitles anahtarı geçersiz veya erişim reddedildi."));
        }
        if resp.status != 200 {
            continue;
        }
        let parsed: serde_json::Value = serde_json::from_slice(&resp.body)
            .map_err(|_| err_io("OpenSubtitles yanıtı okunamadı."))?;
        let Some(items) = parsed["data"].as_array() else {
            continue;
        };
        let mut best: Option<((i32, u64), i64, String)> = None;
        for item in items {
            let attr = &item["attributes"];
            let Some(file) = attr["files"].as_array().and_then(|arr| arr.first()) else {
                continue;
            };
            let Some(file_id) = file["file_id"].as_i64().filter(|id| *id > 0) else {
                continue;
            };
            let fname = file["file_name"].as_str().unwrap_or("subtitle.srt").to_owned();
            let release = attr["release"].as_str().unwrap_or("");
            let sdh = attr["hearing_impaired"].as_bool().unwrap_or(false);
            let downloads = attr["download_count"].as_u64().unwrap_or(0);
            let key = score_opensubtitles_item(&video_lower, release, &fname, sdh, downloads);
            if best.as_ref().map(|(b, _, _)| key > *b).unwrap_or(true) {
                best = Some((key, file_id, fname));
            }
        }
        if let Some((_, file_id, fname)) = best {
            return Ok(Some((file_id, fname)));
        }
    }
    Ok(None)
}

fn download_opensubtitles_bytes(api_key: &str, file_id: i64) -> Result<Vec<u8>, AppError> {
    let body = serde_json::to_vec(&serde_json::json!({ "file_id": file_id }))
        .map_err(|_| err_io("İstek hazırlanamadı."))?;
    let headers = [
        ("Api-Key", api_key),
        ("User-Agent", "MediAsist v0.1.2"),
        ("Content-Type", "application/json"),
        ("Accept", "application/json"),
    ];
    let resp = crate::winhttp::https_post(
        "https://api.opensubtitles.com/api/v1/download",
        &["api.opensubtitles.com"],
        &headers,
        &body,
        12_000,
        1024 * 1024,
    )
    .map_err(|_| err_io("OpenSubtitles indirme bağlantısı alınamadı."))?;
    if matches!(resp.status, 401 | 403) {
        return Err(err_invalid("OpenSubtitles anahtarı geçersiz veya günlük indirme kotası doldu."));
    }
    if resp.status != 200 {
        return Err(err_io(&format!("OpenSubtitles HTTP {} döndürdü.", resp.status)));
    }
    let parsed: serde_json::Value = serde_json::from_slice(&resp.body)
        .map_err(|_| err_io("OpenSubtitles indirme yanıtı okunamadı."))?;
    let link = parsed["link"]
        .as_str()
        .ok_or_else(|| err_io("OpenSubtitles indirme bağlantısı bulunamadı."))?;
    let file_host = link
        .strip_prefix("https://")
        .and_then(|s| s.split('/').next())
        .filter(|h| h.ends_with("opensubtitles.com") || h.ends_with("opensubtitles.org"))
        .ok_or_else(|| err_io("Güvenilmeyen altyazı indirme sunucusu."))?;
    let dl_headers = [("User-Agent", "MediAsist v0.1.2")];
    let dl = crate::winhttp::https_get(link, &[file_host], &dl_headers, 15_000, 4 * 1024 * 1024)
        .map_err(|_| err_io("Altyazı dosyası indirilemedi."))?;
    if dl.status != 200 || dl.body.is_empty() {
        return Err(err_io("İndirilen altyazı dosyası boş veya geçersiz."));
    }
    Ok(dl.body)
}

#[tauri::command]
pub async fn download_opensubtitles_for_pairing<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    extras: State<'_, SubtitleStudioExtras>,
    video_names: Vec<String>,
    language: String,
) -> Result<BatchOpenSubtitlesResultDto, AppError> {
    if video_names.is_empty() {
        return Ok(BatchOpenSubtitlesResultDto {
            downloaded: 0,
            skipped: 0,
            not_found: Vec::new(),
            errors: Vec::new(),
        });
    }
    let api_key = crate::commands::release_preferences::load_stored_service_key(
        &app,
        crate::commands::release_preferences::ServiceKey::Opensubtitles,
    )
    .ok_or_else(|| err_invalid("Önce Ayarlar → Servis Anahtarları bölümünden OpenSubtitles anahtarını kaydedin."))?;
    let lang = match language.trim().to_ascii_lowercase().as_str() {
        "en" | "eng" => "en",
        "de" | "ger" => "de",
        "fr" | "fre" => "fr",
        "es" | "spa" => "es",
        _ => "tr",
    }
    .to_owned();
    let targets: Vec<(String, PathBuf)> = {
        let guard = extras.pairing_files.lock().map_err(|_| err_io("Eşleştirme listesi okunamadı."))?;
        let all_files = guard.as_ref().ok_or_else(|| err_invalid("Önce eşleştirme listesine video ekleyin."))?;
        video_names
            .iter()
            .filter_map(|name| {
                all_files
                    .iter()
                    .find(|p| p.file_name().and_then(|n| n.to_str()) == Some(name.as_str()))
                    .map(|p| (name.clone(), p.clone()))
            })
            .collect()
    };
    if targets.is_empty() {
        return Err(err_invalid("Eşleştirme listesinde uygun video bulunamadı."));
    }
    let (result, added_paths) = tauri::async_runtime::spawn_blocking(move || {
        let mut downloaded = 0usize;
        let mut skipped = 0usize;
        let mut not_found = Vec::new();
        let mut errors = Vec::new();
        let mut added = Vec::new();
        for (name, video_path) in targets {
            let Some(parent) = video_path.parent() else {
                skipped += 1;
                continue;
            };
            let stem = video_path
                .file_stem()
                .and_then(|s| s.to_str())
                .unwrap_or("subtitle");
            let dest_path = parent.join(format!("{stem}.{lang}.srt"));
            if dest_path.exists() {
                added.push(dest_path);
                skipped += 1;
                continue;
            }
            match fetch_best_opensubtitles_file(&api_key, &lang, &name) {
                Ok(Some((file_id, _))) => match download_opensubtitles_bytes(&api_key, file_id) {
                    Ok(bytes) => {
                        if let Err(err) = std::fs::write(&dest_path, &bytes) {
                            errors.push(format!("{name}: kaydedilemedi ({err})"));
                        } else {
                            added.push(dest_path);
                            downloaded += 1;
                        }
                    }
                    Err(e) => {
                        errors.push(format!("{name}: {}", e.message));
                        if matches!(e.code, ErrorCode::InvalidInput) {
                            break;
                        }
                    }
                },
                Ok(None) => not_found.push(name),
                Err(e) => {
                    errors.push(format!("{name}: {}", e.message));
                    if matches!(e.code, ErrorCode::InvalidInput) {
                        break;
                    }
                }
            }
        }
        (
            BatchOpenSubtitlesResultDto {
                downloaded,
                skipped,
                not_found,
                errors,
            },
            added,
        )
    })
    .await
    .map_err(|_| err_io("Toplu altyazı indirme tamamlanamadı."))?;

    if !added_paths.is_empty() {
        let mut guard = extras.pairing_files.lock().map_err(|_| err_io("Eşleştirme listesi güncellenemedi."))?;
        let files = guard.get_or_insert_with(Vec::new);
        for path in added_paths {
            if !files.iter().any(|existing| existing == &path) {
                files.push(path);
            }
        }
    }
    Ok(result)
}

#[tauri::command]
pub async fn save_translated_subtitle_as<R: tauri::Runtime>(
    window: tauri::WebviewWindow<R>,
    cues: Vec<Cue>,
    default_name: String,
    format: String,
    encoding: Option<String>,
) -> Result<String, AppError> {
    let ext = format.trim().trim_start_matches('.').to_ascii_lowercase();
    if !matches!(
        ext.as_str(),
        "srt" | "vtt" | "ass" | "ssa" | "sub" | "sbv" | "lrc" | "ttml" | "txt"
    ) {
        return Err(err_invalid("Desteklenmeyen altyazı biçimi."));
    }
    if cues.is_empty() {
        return Err(err_invalid("Kaydedilecek altyazı satırı yok."));
    }
    let clean_name = default_name
        .trim()
        .replace(['<', '>', ':', '"', '/', '\\', '|', '?', '*'], "_");
    let suggested = if clean_name.is_empty() {
        format!("ceviri.{ext}")
    } else if clean_name.to_ascii_lowercase().ends_with(&format!(".{ext}")) {
        clean_name
    } else {
        format!("{clean_name}.{ext}")
    };
    let target = crate::commands::folder_picker::pick_save_path(window, &ext, &suggested).await?;
    tauri::async_runtime::spawn_blocking(move || {
        let target_ext = target
            .extension()
            .and_then(|e| e.to_str())
            .map(|e| e.to_ascii_lowercase())
            .filter(|e| {
                matches!(
                    e.as_str(),
                    "srt" | "vtt" | "ass" | "ssa" | "sub" | "sbv" | "lrc" | "ttml" | "txt"
                )
            })
            .unwrap_or_else(|| ext.clone());
        let suffix = format!(".{target_ext}");
        let mut payload = crate::subtitle::export::render_export_bytes(&cues, &suffix, None, None)
            .map_err(|m| err_invalid(&m))?;
        if let Some(enc_label) = encoding.as_deref().map(str::trim).filter(|s| !s.is_empty())
            && target_ext == "srt"
            && let Ok(enc) = crate::subtitle::SrtEncoding::from_label(enc_label)
            && enc != crate::subtitle::SrtEncoding::Utf8
            && let Ok(text) = std::str::from_utf8(&payload)
        {
            payload = crate::subtitle::encoding::encode_with_encoding(text, enc)
                .map_err(|m| err_invalid(&m))?;
        }
        let parent = target.parent().ok_or_else(|| err_invalid("Geçersiz kayıt klasörü."))?;
        if !parent.is_dir() {
            fs::create_dir_all(parent).map_err(|_| err_io("Kayıt klasörü oluşturulamadı."))?;
        }
        fs::write(&target, &payload).map_err(|e| err_io(&format!("Dosya yazılamadı: {e}")))?;
        Ok(target.to_string_lossy().into_owned())
    })
    .await
    .map_err(|_| err_io("Çeviri dosyası kaydedilemedi."))?
}
