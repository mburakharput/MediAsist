//! TMDB poster search and reversible Windows folder icons (`desktop.ini` + `.mediasist-poster.ico`).
//! Uses the saved DPAPI TMDB token from `Ayarlar/tmdb.dpapi` and zero external Cargo dependencies.
#![cfg(windows)]

use crate::{
    contracts::{AppError, ErrorCode},
    settings::dpapi_load_token,
    winhttp::https_get,
};
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    ffi::OsStr,
    fs,
    os::windows::{ffi::OsStrExt, fs::MetadataExt},
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicU64, Ordering},
        Mutex,
    },
    time::{SystemTime, UNIX_EPOCH},
};
use tauri::{AppHandle, Manager, Runtime, State, WebviewWindow};

const ICON_FILE: &str = ".mediasist-poster.ico";
const MARKER_FILE: &str = ".mediasist-poster.json";
const FILE_ATTRIBUTE_READONLY: u32 = 0x1;
const FILE_ATTRIBUTE_HIDDEN: u32 = 0x2;
const FILE_ATTRIBUTE_SYSTEM: u32 = 0x4;
const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x0400;
const INVALID_FILE_ATTRIBUTES: u32 = u32::MAX;
const SHCNE_ASSOCCHANGED: i32 = 0x0800_0000;

fn is_reparse_point(attributes: u32) -> bool {
    (attributes & FILE_ATTRIBUTE_REPARSE_POINT) != 0
}

#[link(name = "kernel32")]
unsafe extern "system" {
    fn GetFileAttributesW(lp_file_name: *const u16) -> u32;
    fn SetFileAttributesW(lp_file_name: *const u16, dw_file_attributes: u32) -> i32;
}

#[link(name = "shell32")]
unsafe extern "system" {
    fn SHChangeNotify(
        w_event_id: i32,
        u_flags: u32,
        dw_item1: *const core::ffi::c_void,
        dw_item2: *const core::ffi::c_void,
    );
}

#[derive(Default)]
pub struct PosterIconState {
    selected_folder: Mutex<Option<PathBuf>>,
    folders: Mutex<HashMap<u64, PathBuf>>,
    next_folder_id: AtomicU64,
    enrichment_cache: Mutex<HashMap<String, EnrichedPosterMetadataDto>>,
}

#[derive(Clone, Debug, Default, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct EnrichedPosterMetadataDto {
    pub imdb_id: Option<String>,
    pub imdb_rating: Option<String>,
    pub imdb_votes: Option<String>,
    pub translated_overview: Option<String>,
    pub media_label: Option<String>,
    pub genres: Option<String>,
    pub network: Option<String>,
    pub tmdb_rating: Option<String>,
}

#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct PosterTargetFolderDto {
    pub id: u64,
    pub name: String,
    pub inferred_query: String,
    pub inferred_year: String,
    pub inferred_kind: String,
    pub has_icon: bool,
}

#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TmdbPosterItemDto {
    pub id: u64,
    pub title: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub original_title: Option<String>,
    pub year: String,
    pub overview: String,
    pub poster_path: Option<String>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
struct PosterMarkerState {
    version: u32,
    folder_attrs: u32,
    ini_attrs: Option<u32>,
    backup: Option<String>,
    identity: serde_json::Value,
    icon: String,
    ini_hash: String,
    icon_hash: String,
    backup_hash: Option<String>,
}

fn err(code: ErrorCode, msg: &str) -> AppError {
    AppError {
        code,
        message: msg.to_owned(),
        retryable: false,
    }
}

fn wide_null(path: &Path) -> Vec<u16> {
    let mut wide: Vec<u16> = OsStr::new(path).encode_wide().collect();
    wide.push(0);
    wide
}

fn get_attrs(path: &Path) -> Result<u32, AppError> {
    let w = wide_null(path);
    let attrs = unsafe { GetFileAttributesW(w.as_ptr()) };
    if attrs == INVALID_FILE_ATTRIBUTES {
        return Err(err(ErrorCode::Io, "Klasör veya dosya öznitelikleri okunamadı."));
    }
    Ok(attrs)
}

fn set_attrs(path: &Path, attrs: u32) -> Result<(), AppError> {
    let w = wide_null(path);
    let ok = unsafe { SetFileAttributesW(w.as_ptr(), attrs) };
    if ok == 0 {
        return Err(err(ErrorCode::Io, "Klasör veya dosya öznitelikleri güncellenemedi."));
    }
    Ok(())
}

fn notify_shell() {
    unsafe {
        SHChangeNotify(SHCNE_ASSOCCHANGED, 0, core::ptr::null(), core::ptr::null());
    }
}

fn sha256_hex(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    digest.iter().map(|b| format!("{b:02x}")).collect()
}

fn url_encode(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    for &b in input.as_bytes() {
        if b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.' | b'~') {
            out.push(b as char);
        } else if b == b' ' {
            out.push_str("%20");
        } else {
            out.push_str(&format!("%{b:02X}"));
        }
    }
    out
}

fn base64_encode(bytes: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for chunk in bytes.chunks(3) {
        let b0 = u32::from(chunk[0]);
        let b1 = u32::from(*chunk.get(1).unwrap_or(&0));
        let b2 = u32::from(*chunk.get(2).unwrap_or(&0));
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(TABLE[((n >> 18) & 0x3f) as usize] as char);
        out.push(TABLE[((n >> 12) & 0x3f) as usize] as char);
        if chunk.len() > 1 {
            out.push(TABLE[((n >> 6) & 0x3f) as usize] as char);
        } else {
            out.push('=');
        }
        if chunk.len() > 2 {
            out.push(TABLE[(n & 0x3f) as usize] as char);
        } else {
            out.push('=');
        }
    }
    out
}

fn infer_query_and_year(folder_name: &str) -> (String, String) {
    let mut year = String::new();
    let mut cleaned = folder_name.replace(['.', '_'], " ");
    for token in cleaned.split(|c: char| !c.is_ascii_alphanumeric()) {
        if token.len() == 4
            && token.bytes().all(|b| b.is_ascii_digit())
            && let Ok(y) = token.parse::<u16>()
            && (1900..=2099).contains(&y)
        {
            year = token.to_owned();
            break;
        }
    }
    if let Some(pos) = cleaned.find('(') {
        cleaned.truncate(pos);
    }
    let cleaned_words: Vec<&str> = cleaned
        .split_whitespace()
        .take_while(|w| {
            let lower = w.to_ascii_lowercase();
            !(lower.starts_with('s')
                && lower.len() >= 2
                && lower.len() <= 3
                && lower[1..].bytes().all(|b| b.is_ascii_digit()))
                && lower != "sezon"
                && lower != "season"
                && w != &year
        })
        .collect();
    let query = cleaned_words.join(" ").trim().to_owned();
    (if query.is_empty() { folder_name.to_owned() } else { query }, year)
}

fn load_tmdb_token<R: Runtime>(app: &AppHandle<R>) -> Result<String, AppError> {
    let dir = app
        .path()
        .app_local_data_dir()
        .map_err(|_| err(ErrorCode::Io, "Ayarlar klasörü okunamadı."))?;
    let path = dir.join("Ayarlar").join("tmdb.dpapi");
    let token = dpapi_load_token(&path).trim().to_owned();
    if token.is_empty() {
        return Err(err(
            ErrorCode::InvalidInput,
            "TMDB anahtarı kayıtlı değil. Önce Ayarlar > Servis Anahtarları bölümünden TMDB anahtarınızı kaydedin.",
        ));
    }
    Ok(token)
}

fn wrap_png_as_ico(png: &[u8]) -> Result<Vec<u8>, AppError> {
    const PNG_SIG: &[u8; 8] = b"\x89PNG\r\n\x1a\n";
    if png.len() < 24 || png.len() > 2 * 1024 * 1024 || !png.starts_with(PNG_SIG) {
        return Err(err(ErrorCode::InvalidInput, "Geçerli PNG simge verisi oluşturulamadı."));
    }
    let len = u32::try_from(png.len())
        .map_err(|_| err(ErrorCode::InvalidInput, "Simge boyutu sınırı aşıyor."))?;
    let mut ico = Vec::with_capacity(22 + png.len());
    // ICONDIR (6 bytes): reserved=0, type=1 (ICO), count=1
    ico.extend_from_slice(&0u16.to_le_bytes());
    ico.extend_from_slice(&1u16.to_le_bytes());
    ico.extend_from_slice(&1u16.to_le_bytes());
    // ICONDIRENTRY (16 bytes): 0x0 = 256x256, colors=0, reserved=0, planes=1, bpp=32, size, offset=22
    ico.extend_from_slice(&[0u8, 0u8, 0u8, 0u8]);
    ico.extend_from_slice(&1u16.to_le_bytes());
    ico.extend_from_slice(&32u16.to_le_bytes());
    ico.extend_from_slice(&len.to_le_bytes());
    ico.extend_from_slice(&22u32.to_le_bytes());
    ico.extend_from_slice(png);
    Ok(ico)
}

fn encode_utf16_le_bom(text: &str) -> Vec<u8> {
    let mut out = Vec::with_capacity(2 + text.len() * 2);
    out.extend_from_slice(&[0xFF, 0xFE]);
    for unit in text.encode_utf16() {
        out.extend_from_slice(&unit.to_le_bytes());
    }
    out
}

fn decode_ini_text(raw: &[u8]) -> Result<String, AppError> {
    if raw.starts_with(&[0xFF, 0xFE]) {
        let units: Vec<u16> = raw[2..]
            .chunks_exact(2)
            .map(|c| u16::from_le_bytes([c[0], c[1]]))
            .collect();
        return String::from_utf16(&units)
            .map_err(|_| err(ErrorCode::InvalidInput, "Mevcut desktop.ini okunamadı."));
    }
    if raw.starts_with(&[0xFE, 0xFF]) {
        let units: Vec<u16> = raw[2..]
            .chunks_exact(2)
            .map(|c| u16::from_be_bytes([c[0], c[1]]))
            .collect();
        return String::from_utf16(&units)
            .map_err(|_| err(ErrorCode::InvalidInput, "Mevcut desktop.ini okunamadı."));
    }
    let stripped = raw.strip_prefix(&[0xEF, 0xBB, 0xBF]).unwrap_or(raw);
    String::from_utf8(stripped.to_vec())
        .map_err(|_| err(ErrorCode::InvalidInput, "Mevcut desktop.ini kodlaması okunamadı; değiştirilmedi."))
}

fn build_desktop_ini(raw: Option<&[u8]>) -> Result<Vec<u8>, AppError> {
    let icon_line = format!("IconResource={ICON_FILE},0");
    let content = if let Some(bytes) = raw {
        let text = decode_ini_text(bytes)?;
        let mut out = Vec::new();
        let mut inside = false;
        let mut found = false;
        for line in text.lines() {
            let trimmed = line.trim();
            if trimmed.starts_with('[') && trimmed.ends_with(']') {
                if inside {
                    out.push(icon_line.clone());
                }
                inside = trimmed.eq_ignore_ascii_case("[.ShellClassInfo]");
                if inside {
                    found = true;
                }
                out.push(line.to_owned());
                continue;
            }
            if inside {
                let lower = trimmed.to_ascii_lowercase();
                if lower.starts_with("iconresource")
                    || lower.starts_with("iconfile")
                    || lower.starts_with("iconindex")
                {
                    continue;
                }
            }
            out.push(line.to_owned());
        }
        if inside {
            out.push(icon_line.clone());
        }
        if !found {
            out.push("[.ShellClassInfo]".to_owned());
            out.push(icon_line);
        }
        format!("{}\r\n", out.join("\r\n"))
    } else {
        format!("[.ShellClassInfo]\r\n{icon_line}\r\n")
    };
    Ok(encode_utf16_le_bom(&content))
}

fn ensure_safe_folder(folder: &Path) -> Result<(), AppError> {
    let meta = fs::symlink_metadata(folder)
        .map_err(|_| err(ErrorCode::InvalidInput, "Seçilen klasör bulunamadı."))?;
    if !meta.is_dir() || is_reparse_point(meta.file_attributes()) {
        return Err(err(
            ErrorCode::InvalidInput,
            "Bağlantı veya geçersiz klasöre simge uygulanmaz.",
        ));
    }
    Ok(())
}

fn restore_folder_icon_inner(folder: &Path) -> Result<(), AppError> {
    ensure_safe_folder(folder)?;
    let marker_path = folder.join(MARKER_FILE);
    let ini_path = folder.join("desktop.ini");
    let icon_path = folder.join(ICON_FILE);

    let marker_text = fs::read_to_string(&marker_path)
        .map_err(|_| err(ErrorCode::InvalidInput, "Bu klasörde MediAsist simge kaydı bulunamadı."))?;
    let state: PosterMarkerState = serde_json::from_str(&marker_text)
        .map_err(|_| err(ErrorCode::InvalidInput, "Simge kaydı okunamadı."))?;
    if state.version != 1 || state.icon != ICON_FILE {
        return Err(err(ErrorCode::InvalidInput, "Simge kaydı geçersiz."));
    }
    for p in [&ini_path, &icon_path, &marker_path] {
        if let Ok(m) = fs::symlink_metadata(p)
            && is_reparse_point(m.file_attributes())
        {
            return Err(err(ErrorCode::InvalidInput, "Simge dosyası bağlantı; işlem durduruldu."));
        }
    }
    let ini_bytes = fs::read(&ini_path)
        .map_err(|_| err(ErrorCode::Conflict, "desktop.ini bulunamadı; geri alma durduruldu."))?;
    if sha256_hex(&ini_bytes) != state.ini_hash {
        return Err(err(
            ErrorCode::Conflict,
            "desktop.ini sonradan değişmiş; güvenlik için geri alınmadı.",
        ));
    }
    let icon_bytes = fs::read(&icon_path)
        .map_err(|_| err(ErrorCode::Conflict, "Simge dosyası bulunamadı; geri alma durduruldu."))?;
    if sha256_hex(&icon_bytes) != state.icon_hash {
        return Err(err(
            ErrorCode::Conflict,
            "Simge dosyası sonradan değişmiş; güvenlik için geri alınmadı.",
        ));
    }

    let backup_raw = if let Some(ref bname) = state.backup {
        if !bname.starts_with(".mediasist-desktop-")
            || !bname.ends_with(".bak")
            || bname.contains(['\\', '/'])
        {
            return Err(err(ErrorCode::InvalidInput, "Yedek yolu geçersiz."));
        }
        let bpath = folder.join(bname);
        if let Ok(m) = fs::symlink_metadata(&bpath)
            && is_reparse_point(m.file_attributes())
        {
            return Err(err(ErrorCode::InvalidInput, "Yedek bir bağlantı olamaz."));
        }
        let raw = fs::read(&bpath)
            .map_err(|_| err(ErrorCode::Conflict, "Önceki desktop.ini yedeği bulunamadı."))?;
        if state.backup_hash.as_deref() != Some(sha256_hex(&raw).as_str()) {
            return Err(err(
                ErrorCode::Conflict,
                "Yedek doğrulanamadı; mevcut desktop.ini korundu.",
            ));
        }
        Some((bpath, raw))
    } else {
        None
    };

    let cur_ini_attrs = get_attrs(&ini_path)?;
    set_attrs(&ini_path, cur_ini_attrs & !(FILE_ATTRIBUTE_READONLY | FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM))?;
    if let Some((bpath, raw)) = backup_raw {
        fs::write(&ini_path, &raw)
            .map_err(|_| err(ErrorCode::Io, "Önceki desktop.ini geri yazılamadı."))?;
        if let Some(orig) = state.ini_attrs {
            let _ = set_attrs(&ini_path, orig);
        }
        let _ = fs::remove_file(&bpath);
    } else {
        let _ = fs::remove_file(&ini_path);
    }
    let _ = set_attrs(folder, state.folder_attrs);
    let _ = fs::remove_file(&icon_path);
    let _ = fs::remove_file(&marker_path);
    notify_shell();
    Ok(())
}

pub(crate) fn install_folder_icon_inner(
    folder: &Path,
    png_bytes: &[u8],
    identity: serde_json::Value,
) -> Result<(), AppError> {
    ensure_safe_folder(folder)?;
    let ico_bytes = wrap_png_as_ico(png_bytes)?;
    let marker_path = folder.join(MARKER_FILE);
    let icon_path = folder.join(ICON_FILE);
    let ini_path = folder.join("desktop.ini");

    // If a previous MediAsist icon exists, cleanly restore it first so replacement is seamless.
    if marker_path.is_file() {
        restore_folder_icon_inner(folder)?;
    } else if icon_path.exists() {
        let _ = fs::remove_file(&icon_path);
    }

    for p in [&ini_path, &icon_path] {
        if let Ok(m) = fs::symlink_metadata(p)
            && is_reparse_point(m.file_attributes())
        {
            return Err(err(ErrorCode::InvalidInput, "Simge dosya yolu bir bağlantı olamaz."));
        }
    }

    let old_folder_attrs = get_attrs(folder)?;
    let existing_ini = if ini_path.is_file() {
        Some((
            fs::read(&ini_path).map_err(|_| err(ErrorCode::Io, "Mevcut desktop.ini okunamadı."))?,
            get_attrs(&ini_path)?,
        ))
    } else {
        None
    };

    let new_ini = build_desktop_ini(existing_ini.as_ref().map(|(b, _)| b.as_slice()))?;
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let backup_name = existing_ini
        .as_ref()
        .map(|_| format!(".mediasist-desktop-{nanos:032x}.bak"));

    let state = PosterMarkerState {
        version: 1,
        folder_attrs: old_folder_attrs,
        ini_attrs: existing_ini.as_ref().map(|(_, a)| *a),
        backup: backup_name.clone(),
        identity,
        icon: ICON_FILE.to_owned(),
        ini_hash: sha256_hex(&new_ini),
        icon_hash: sha256_hex(&ico_bytes),
        backup_hash: existing_ini.as_ref().map(|(b, _)| sha256_hex(b)),
    };

    if let (Some(bname), Some((raw, _))) = (&backup_name, &existing_ini) {
        let bpath = folder.join(bname);
        fs::write(&bpath, raw)
            .map_err(|_| err(ErrorCode::Io, "Mevcut desktop.ini yedeklenemedi."))?;
        let _ = set_attrs(&bpath, FILE_ATTRIBUTE_HIDDEN);
    }
    fs::write(&icon_path, &ico_bytes)
        .map_err(|_| err(ErrorCode::Io, "Klasör simge dosyası yazılamadı."))?;
    let _ = set_attrs(&icon_path, FILE_ATTRIBUTE_HIDDEN);

    let marker_json = serde_json::to_string_pretty(&state)
        .map_err(|_| err(ErrorCode::Internal, "Simge kaydı serileştirilemedi."))?;
    fs::write(&marker_path, marker_json.as_bytes())
        .map_err(|_| err(ErrorCode::Io, "Simge kaydı yazılamadı."))?;
    let _ = set_attrs(&marker_path, FILE_ATTRIBUTE_HIDDEN);

    if let Some((_, attrs)) = &existing_ini {
        let _ = set_attrs(
            &ini_path,
            attrs & !(FILE_ATTRIBUTE_READONLY | FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM),
        );
    }
    fs::write(&ini_path, &new_ini)
        .map_err(|_| err(ErrorCode::Io, "desktop.ini yazılamadı."))?;
    let ini_base_attrs = existing_ini.as_ref().map(|(_, a)| *a).unwrap_or(0);
    let _ = set_attrs(&ini_path, ini_base_attrs | FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM);
    let _ = set_attrs(folder, old_folder_attrs | FILE_ATTRIBUTE_READONLY);
    notify_shell();
    Ok(())
}

fn store_target_folder(
    state: &PosterIconState,
    folder: PathBuf,
) -> Result<PosterTargetFolderDto, AppError> {
    ensure_safe_folder(&folder)?;
    let name = folder
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("Klasör")
        .to_owned();
fn is_video_extension(path: &Path) -> bool {
    path.extension()
        .and_then(|e| e.to_str())
        .is_some_and(|ext| {
            matches!(
                ext.to_ascii_lowercase().as_str(),
                "mkv" | "mp4" | "avi" | "mov" | "wmv" | "m4v" | "ts" | "webm"
            )
        })
}

fn has_season_marker(text: &str) -> bool {
    let lower = text.to_ascii_lowercase();
    if lower.contains("season ") || lower.contains("sezon ") || lower.contains("mini dizi") {
        return true;
    }
    let bytes = lower.as_bytes();
    for i in 0..bytes.len() {
        if bytes[i] == b's' && (i == 0 || !bytes[i - 1].is_ascii_alphanumeric()) {
            let mut j = i + 1;
            while j < bytes.len() && bytes[j].is_ascii_digit() {
                j += 1;
            }
            let digits = j - (i + 1);
            if (1..=2).contains(&digits) && (j == bytes.len() || !bytes[j].is_ascii_alphanumeric()) {
                return true;
            }
        }
    }
    false
}

fn has_episode_marker(name: &str) -> bool {
    let lower = name.to_ascii_lowercase();
    let bytes = lower.as_bytes();
    for i in 0..bytes.len() {
        // S01E01 / S1E2
        if bytes[i] == b's' && (i == 0 || !bytes[i - 1].is_ascii_alphanumeric()) {
            let mut j = i + 1;
            while j < bytes.len() && bytes[j].is_ascii_digit() {
                j += 1;
            }
            if (1..=2).contains(&(j - (i + 1))) && j < bytes.len() && bytes[j] == b'e' {
                let mut k = j + 1;
                while k < bytes.len() && bytes[k].is_ascii_digit() {
                    k += 1;
                }
                if (1..=3).contains(&(k - (j + 1))) {
                    return true;
                }
            }
        }
        // 1x01
        if bytes[i] == b'x' && i > 0 && bytes[i - 1].is_ascii_digit() && i + 1 < bytes.len() && bytes[i + 1].is_ascii_digit() {
            let before_ok = i < 2 || !bytes[i - 2].is_ascii_alphabetic();
            if before_ok {
                return true;
            }
        }
    }
    lower.contains("episode ") || lower.contains("bölüm ") || lower.contains("bolum ")
}

fn has_year_range_marker(text: &str) -> bool {
    // Matches "(2024 –)", "(2024-)", "(2020-2024)", "(2020 – 2024)"
    let chars: Vec<char> = text.chars().collect();
    for i in 0..chars.len() {
        if i + 4 <= chars.len()
            && (chars[i] == '1' || chars[i] == '2')
            && chars[i..i + 4].iter().all(|c| c.is_ascii_digit())
        {
            let mut j = i + 4;
            while j < chars.len() && chars[j] == ' ' {
                j += 1;
            }
            if j < chars.len() && matches!(chars[j], '-' | '–' | '—') {
                return true;
            }
        }
    }
    false
}

fn infer_kind_from_folder(folder: &Path, folder_name: &str) -> String {
    if has_year_range_marker(folder_name) || has_season_marker(folder_name) {
        return "Dizi".to_owned();
    }
    let mut video_count = 0usize;
    let mut visited = 0usize;
    let mut dirs_to_scan: Vec<(PathBuf, u8)> = vec![(folder.to_path_buf(), 0)];
    while let Some((dir, depth)) = dirs_to_scan.pop() {
        let Ok(entries) = std::fs::read_dir(&dir) else {
            continue;
        };
        for entry in entries.flatten() {
            visited += 1;
            if visited > 80 {
                break;
            }
            let path = entry.path();
            let entry_name = entry.file_name().to_string_lossy().into_owned();
            if path.is_dir() {
                if has_season_marker(&entry_name) {
                    return "Dizi".to_owned();
                }
                if depth < 1 {
                    dirs_to_scan.push((path, depth + 1));
                }
            } else if path.is_file() && is_video_extension(&path) {
                if has_episode_marker(&entry_name) {
                    return "Dizi".to_owned();
                }
                video_count += 1;
                if video_count >= 2 {
                    return "Dizi".to_owned();
                }
            }
        }
    }
    if video_count == 1 {
        "Film".to_owned()
    } else {
        "Dizi".to_owned()
    }
}

    let (inferred_query, inferred_year) = infer_query_and_year(&name);
    let inferred_kind = infer_kind_from_folder(&folder, &name);
    let has_icon = folder.join(MARKER_FILE).is_file();
    let id = {
        let mut map = state
            .folders
            .lock()
            .map_err(|_| err(ErrorCode::Internal, "Klasör listesi saklanamadı."))?;
        if let Some((&existing_id, _)) = map.iter().find(|(_, p)| *p == &folder) {
            existing_id
        } else {
            let new_id = state.next_folder_id.fetch_add(1, Ordering::Relaxed) + 1;
            map.insert(new_id, folder.clone());
            new_id
        }
    };
    *state
        .selected_folder
        .lock()
        .map_err(|_| err(ErrorCode::Internal, "Klasör seçimi saklanamadı."))? = Some(folder);
    Ok(PosterTargetFolderDto {
        id,
        name,
        inferred_query,
        inferred_year,
        inferred_kind,
        has_icon,
    })
}

fn resolve_target_folder(
    state: &PosterIconState,
    folder_id: Option<u64>,
    missing_msg: &str,
) -> Result<PathBuf, AppError> {
    if let Some(id) = folder_id {
        let map = state
            .folders
            .lock()
            .map_err(|_| err(ErrorCode::Internal, "Klasör listesi okunamadı."))?;
        if let Some(found) = map.get(&id) {
            return Ok(found.clone());
        }
    }
    state
        .selected_folder
        .lock()
        .map_err(|_| err(ErrorCode::Internal, "Klasör seçimi okunamadı."))?
        .clone()
        .ok_or_else(|| err(ErrorCode::InvalidInput, missing_msg))
}

#[tauri::command]
pub async fn select_poster_target_folder<R: Runtime>(
    window: WebviewWindow<R>,
    state: State<'_, PosterIconState>,
) -> Result<PosterTargetFolderDto, AppError> {
    let folder = super::folder_picker::pick_folder(window).await?;
    store_target_folder(&state, folder)
}

#[tauri::command]
pub fn suggest_last_poster_folder(
    naming_state: State<'_, super::naming::rename::DevelopmentRenameState>,
    state: State<'_, PosterIconState>,
) -> Result<Option<PosterTargetFolderDto>, AppError> {
    let Some(folder) = naming_state.last_working_dir() else {
        return Ok(None);
    };
    Ok(store_target_folder(&state, folder).ok())
}

#[cfg(not(debug_assertions))]
#[tauri::command]
pub fn select_dropped_poster_folder(
    dropped: State<'_, super::archive::ArchiveDropState>,
    state: State<'_, PosterIconState>,
    id: u32,
) -> Result<PosterTargetFolderDto, AppError> {
    let files = dropped
        .take(id)
        .ok_or_else(|| err(ErrorCode::InvalidInput, "Bırakılan klasörün süresi doldu. Yeniden bırakın."))?;
    let first = files
        .first()
        .ok_or_else(|| err(ErrorCode::InvalidInput, "Bir klasör veya dosya bırakın."))?;
    let folder = if first.is_dir() {
        first.clone()
    } else {
        first
            .parent()
            .filter(|p| p.is_dir())
            .map(Path::to_path_buf)
            .ok_or_else(|| err(ErrorCode::InvalidInput, "Geçerli bir klasör bulunamadı."))?
    };
    store_target_folder(&state, folder)
}

#[tauri::command]
pub async fn search_tmdb_posters<R: Runtime>(
    app: AppHandle<R>,
    query: String,
    kind: String,
    year: Option<String>,
) -> Result<Vec<TmdbPosterItemDto>, AppError> {
    let trimmed = query.trim().to_owned();
    if trimmed.is_empty() {
        return Err(err(ErrorCode::InvalidInput, "Arama için dizi veya film adı girin."));
    }
    let token = load_tmdb_token(&app)?;
    let is_series = kind != "Film";
    let year_clean = year
        .unwrap_or_default()
        .trim()
        .to_owned();
    let valid_year = (year_clean.len() == 4 && year_clean.bytes().all(|b| b.is_ascii_digit()))
        .then_some(year_clean);

    tauri::async_runtime::spawn_blocking(move || {
        let route = if is_series { "search/tv" } else { "search/movie" };
        let mut url = format!(
            "https://api.themoviedb.org/3/{route}?query={}&language=tr-TR&include_adult=false",
            url_encode(&trimmed)
        );
        if let Some(y) = valid_year {
            let key = if is_series { "first_air_date_year" } else { "year" };
            url.push_str(&format!("&{key}={y}"));
        }
        let is_v3_key = token.len() == 32 && token.bytes().all(|b| b.is_ascii_hexdigit());
        let auth_header;
        let headers: Vec<(&str, &str)> = if is_v3_key {
            url.push_str(&format!("&api_key={token}"));
            vec![("Accept", "application/json")]
        } else {
            auth_header = format!("Bearer {token}");
            vec![("Accept", "application/json"), ("Authorization", &auth_header)]
        };

        let resp = https_get(&url, &["api.themoviedb.org"], &headers, 15_000, 2 * 1024 * 1024)
            .map_err(|_| err(ErrorCode::ExternalTool, "TMDB bağlantısı kurulamadı. Anahtarı ve internet bağlantısını kontrol edin."))?;
        if resp.status != 200 {
            return Err(err(
                ErrorCode::ExternalTool,
                &format!("TMDB isteği reddedildi (HTTP {}). Anahtarınızı kontrol edin.", resp.status),
            ));
        }
        let json: serde_json::Value = serde_json::from_slice(&resp.body)
            .map_err(|_| err(ErrorCode::ExternalTool, "TMDB yanıtı çözümlenemedi."))?;
        let results = json["results"].as_array().cloned().unwrap_or_default();
        let mut out = Vec::new();
        for item in results.into_iter().take(15) {
            let Some(id) = item["id"].as_u64() else { continue };
            let title = item["name"]
                .as_str()
                .or_else(|| item["title"].as_str())
                .unwrap_or("")
                .trim()
                .to_owned();
            if title.is_empty() {
                continue;
            }
            let date = item["first_air_date"]
                .as_str()
                .or_else(|| item["release_date"].as_str())
                .unwrap_or("");
            let year = date.chars().take(4).collect();
            let overview = item["overview"].as_str().unwrap_or("").trim().to_owned();
            let poster_path = item["poster_path"]
                .as_str()
                .filter(|p| p.starts_with('/'))
                .map(str::to_owned);
            let original_title = item["original_name"]
                .as_str()
                .or_else(|| item["original_title"].as_str())
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(str::to_owned);
            out.push(TmdbPosterItemDto {
                id,
                title,
                original_title,
                year,
                overview,
                poster_path,
            });
        }
        Ok(out)
    })
    .await
    .map_err(|_| err(ErrorCode::Internal, "TMDB araması tamamlanamadı."))?
}

#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TmdbPosterGalleryItemDto {
    pub poster_path: String,
    pub lang: Option<String>,
    pub thumb_data_url: String,
}

#[tauri::command]
pub async fn fetch_tmdb_poster_gallery<R: Runtime>(
    app: AppHandle<R>,
    tmdb_id: u64,
    kind: String,
) -> Result<Vec<TmdbPosterGalleryItemDto>, AppError> {
    if tmdb_id == 0 {
        return Ok(Vec::new());
    }
    let Ok(token) = load_tmdb_token(&app) else {
        return Ok(Vec::new());
    };
    let is_series = kind != "Film";
    tauri::async_runtime::spawn_blocking(move || {
        let route = if is_series { "tv" } else { "movie" };
        let mut url = format!(
            "https://api.themoviedb.org/3/{route}/{tmdb_id}/images?include_image_language=tr,en,null"
        );
        let is_v3_key = token.len() == 32 && token.bytes().all(|b| b.is_ascii_hexdigit());
        let auth_header;
        let headers: Vec<(&str, &str)> = if is_v3_key {
            url.push_str(&format!("&api_key={token}"));
            vec![("Accept", "application/json")]
        } else {
            auth_header = format!("Bearer {token}");
            vec![("Accept", "application/json"), ("Authorization", &auth_header)]
        };
        let resp = match https_get(&url, &["api.themoviedb.org"], &headers, 12_000, 2 * 1024 * 1024) {
            Ok(r) if r.status == 200 => r,
            _ => return Ok(Vec::new()),
        };
        let parsed: serde_json::Value = match serde_json::from_slice(&resp.body) {
            Ok(v) => v,
            Err(_) => return Ok(Vec::new()),
        };
        let Some(posters) = parsed["posters"].as_array() else {
            return Ok(Vec::new());
        };
        let mut seen = std::collections::HashSet::new();
        let mut candidates: Vec<(String, Option<String>)> = Vec::new();
        for p in posters {
            let Some(fp) = p["file_path"].as_str().filter(|s| {
                s.starts_with('/')
                    && s.len() > 1
                    && s.len() <= 128
                    && s[1..].bytes().all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.'))
            }) else {
                continue;
            };
            if !seen.insert(fp.to_owned()) {
                continue;
            }
            let lang = p["iso_639_1"].as_str().filter(|s| !s.is_empty()).map(str::to_owned);
            candidates.push((fp.to_owned(), lang));
            if candidates.len() >= 8 {
                break;
            }
        }
        let mut out = Vec::with_capacity(candidates.len());
        for (poster_path, lang) in candidates {
            let thumb_url = format!("https://image.tmdb.org/t/p/w185{poster_path}");
            if let Ok(img) = https_get(&thumb_url, &["image.tmdb.org"], &[], 10_000, 2 * 1024 * 1024)
                && img.status == 200
                && !img.body.is_empty()
            {
                let mime = if img.body.starts_with(b"\x89PNG\r\n\x1a\n") {
                    "image/png"
                } else {
                    "image/jpeg"
                };
                out.push(TmdbPosterGalleryItemDto {
                    poster_path,
                    lang,
                    thumb_data_url: format!("data:{mime};base64,{}", base64_encode(&img.body)),
                });
            }
        }
        Ok(out)
    })
    .await
    .map_err(|_| err(ErrorCode::Internal, "Poster galerisi yüklenemedi."))?
}

#[tauri::command]
pub async fn fetch_tmdb_poster_preview(poster_path: String) -> Result<String, AppError> {
    let valid = poster_path.starts_with('/')
        && poster_path.len() > 1
        && poster_path.len() <= 128
        && poster_path[1..]
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.'));
    if !valid {
        return Err(err(ErrorCode::InvalidInput, "Poster adresi geçersiz."));
    }
    tauri::async_runtime::spawn_blocking(move || {
        let url = format!("https://image.tmdb.org/t/p/w500{poster_path}");
        let resp = https_get(&url, &["image.tmdb.org"], &[], 20_000, 12 * 1024 * 1024)
            .map_err(|_| err(ErrorCode::ExternalTool, "Poster indirilemedi. İnternet bağlantısını kontrol edin."))?;
        if resp.status != 200 || resp.body.is_empty() {
            return Err(err(ErrorCode::ExternalTool, "Poster görüntüsü alınamadı."));
        }
        let mime = if resp.body.starts_with(b"\x89PNG\r\n\x1a\n") {
            "image/png"
        } else {
            "image/jpeg"
        };
        Ok(format!("data:{mime};base64,{}", base64_encode(&resp.body)))
    })
    .await
    .map_err(|_| err(ErrorCode::Internal, "Poster indirme tamamlanamadı."))?
}

#[tauri::command]
pub async fn apply_poster_folder_icon(
    state: State<'_, PosterIconState>,
    png_bytes: Vec<u8>,
    tmdb_id: u64,
    title: String,
    poster_provider: Option<String>,
    folder_id: Option<u64>,
) -> Result<(), AppError> {
    let folder = resolve_target_folder(&state, folder_id, "Önce simge uygulanacak klasörü seçin.")?;
    let identity = match poster_provider.as_deref() {
        Some("tvmaze") => serde_json::json!({ "tvmaze_id": tmdb_id, "title": title }),
        Some("tmdb") | None => serde_json::json!({ "tmdb_id": tmdb_id, "title": title }),
        Some("custom") => serde_json::json!({ "custom": true, "title": title }),
        _ => return Err(err(ErrorCode::InvalidInput, "Poster kaynağı geçersiz.")),
    };
    tauri::async_runtime::spawn_blocking(move || {
        install_folder_icon_inner(&folder, &png_bytes, identity)
    })
    .await
    .map_err(|_| err(ErrorCode::Internal, "Klasör simgesi uygulanamadı."))?
}

#[derive(serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct NamingFolderPosterItem {
    pub folder: String,
    pub png_bytes: Vec<u8>,
    pub title: String,
}

#[tauri::command]
pub async fn apply_naming_folder_posters(
    rename_state: State<'_, crate::commands::naming::rename::DevelopmentRenameState>,
    items: Vec<NamingFolderPosterItem>,
) -> Result<usize, AppError> {
    let Some(base_root) = rename_state.last_working_dir() else {
        return Ok(0);
    };
    tauri::async_runtime::spawn_blocking(move || {
        let mut applied = 0usize;
        for item in items {
            let Ok(rel) = crate::file_safety::windows_relative_path(&item.folder) else {
                continue;
            };
            let folder = base_root.join(rel);
            if !folder.is_dir() {
                continue;
            }
            let identity = serde_json::json!({ "auto_archive": true, "title": item.title });
            if install_folder_icon_inner(&folder, &item.png_bytes, identity).is_ok() {
                applied += 1;
            }
        }
        Ok(applied)
    })
    .await
    .map_err(|_| err(ErrorCode::Internal, "Klasör posterleri uygulanamadı."))?
}

#[tauri::command]
pub async fn restore_poster_folder_icon(
    state: State<'_, PosterIconState>,
    folder_id: Option<u64>,
) -> Result<(), AppError> {
    let folder = resolve_target_folder(&state, folder_id, "Önce klasör seçin.")?;
    tauri::async_runtime::spawn_blocking(move || restore_folder_icon_inner(&folder))
        .await
        .map_err(|_| err(ErrorCode::Internal, "Klasör simgesi geri alınamadı."))?
}

fn load_omdb_token_optional<R: Runtime>(app: &AppHandle<R>) -> Option<String> {
    if let Ok((path, _dirs)) = super::release_preferences::settings_path(app, "omdb.dpapi") {
        let tok = dpapi_load_token(&path).trim().to_owned();
        if !tok.is_empty() {
            return Some(tok);
        }
    }
    if let Ok(local) = std::env::var("LOCALAPPDATA") {
        let base = PathBuf::from(local);
        for cand in [
            base.join("MediAsist").join("Ayarlar").join("omdb.dpapi"),
            base.join("Programs").join("MediAsist").join("Ayarlar").join("omdb.dpapi"),
        ] {
            let tok = dpapi_load_token(&cand).trim().to_owned();
            if !tok.is_empty() {
                return Some(tok);
            }
        }
    }
    None
}

fn looks_turkish(text: &str) -> bool {
    let turkish_chars = text
        .chars()
        .filter(|c| matches!(c, 'ğ' | 'Ğ' | 'ş' | 'Ş' | 'ı' | 'İ' | 'ç' | 'Ç' | 'ö' | 'Ö' | 'ü' | 'Ü'))
        .count();
    if turkish_chars >= 2 {
        return true;
    }
    let lower = text.to_lowercase();
    let tr_words = [" bir ", " ve ", " için ", " olan ", " olarak ", " ile ", " bu ", " ancak "];
    tr_words.iter().filter(|w| lower.contains(*w)).count() >= 2
}

fn translate_overview_to_tr(text: &str) -> Option<String> {
    let trimmed = text.trim();
    if trimmed.is_empty() || looks_turkish(trimmed) {
        return None;
    }
    let clipped: String = trimmed.chars().take(1200).collect();
    let url = format!(
        "https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=tr&dt=t&q={}",
        url_encode(&clipped)
    );
    let resp = https_get(
        &url,
        &["translate.googleapis.com"],
        &[("Accept", "application/json")],
        4_500,
        256 * 1024,
    )
    .ok()?;
    if resp.status != 200 {
        return None;
    }
    let json: serde_json::Value = serde_json::from_slice(&resp.body).ok()?;
    let segments = json.get(0)?.as_array()?;
    let mut out = String::new();
    for seg in segments {
        if let Some(part) = seg.get(0).and_then(|v| v.as_str()) {
            out.push_str(part);
        }
    }
    let cleaned = out.trim().to_owned();
    (!cleaned.is_empty() && cleaned != trimmed).then_some(cleaned)
}

fn fetch_tmdb_imdb_id(token: &str, provider_id: u64, is_series: bool) -> Option<String> {
    let route = if is_series { "tv" } else { "movie" };
    let mut url = format!("https://api.themoviedb.org/3/{route}/{provider_id}/external_ids");
    let is_v3_key = token.len() == 32 && token.bytes().all(|b| b.is_ascii_hexdigit());
    let auth_header;
    let headers: Vec<(&str, &str)> = if is_v3_key {
        url.push_str(&format!("?api_key={token}"));
        vec![("Accept", "application/json")]
    } else {
        auth_header = format!("Bearer {token}");
        vec![("Accept", "application/json"), ("Authorization", &auth_header)]
    };
    let resp = https_get(&url, &["api.themoviedb.org"], &headers, 4_000, 128 * 1024).ok()?;
    if resp.status != 200 {
        return None;
    }
    let json: serde_json::Value = serde_json::from_slice(&resp.body).ok()?;
    json["imdb_id"]
        .as_str()
        .map(str::trim)
        .filter(|id| id.starts_with("tt") && id.len() >= 6)
        .map(str::to_owned)
}

fn fetch_imdb_rating_by_id(imdb_id: &str, omdb_key: Option<&str>) -> (Option<String>, Option<String>) {
    if !imdb_id.starts_with("tt") || !imdb_id[2..].bytes().all(|b| b.is_ascii_digit()) {
        return (None, None);
    }
    if let Some(key) = omdb_key {
        let url = format!("https://www.omdbapi.com/?i={imdb_id}&apikey={}", url_encode(key));
        if let Ok(resp) = https_get(&url, &["www.omdbapi.com"], &[("Accept", "application/json")], 4_000, 128 * 1024) {
            if resp.status == 200 {
                if let Ok(json) = serde_json::from_slice::<serde_json::Value>(&resp.body) {
                    if json["Response"] == "True" {
                        let rating = json["imdbRating"]
                            .as_str()
                            .map(str::trim)
                            .filter(|s| !s.is_empty() && *s != "N/A")
                            .map(str::to_owned);
                        let votes = json["imdbVotes"]
                            .as_str()
                            .map(str::trim)
                            .filter(|s| !s.is_empty() && *s != "N/A")
                            .map(str::to_owned);
                        if rating.is_some() {
                            return (rating, votes);
                        }
                    }
                }
            }
        }
    }

    let headers = [
        ("Accept", "text/html,application/xhtml+xml"),
        ("Accept-Language", "en-US,en;q=0.9"),
        ("Accept-Encoding", "identity"),
        ("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"),
    ];
    let urls = [
        format!("https://www.imdb.com/title/{imdb_id}/"),
        format!("https://m.imdb.com/title/{imdb_id}/"),
    ];
    for url in &urls {
        let Ok(resp) = https_get(url, &["www.imdb.com", "m.imdb.com"], &headers, 4_000, 3_072 * 1024) else {
            continue;
        };
        if resp.status != 200 || resp.body.is_empty() {
            continue;
        }
        let html = String::from_utf8_lossy(&resp.body);
        let marker = r#"type="application/ld+json">"#;
        let mut search_from = 0usize;
        while let Some(rel) = html[search_from..].find(marker) {
            let start = search_from + rel + marker.len();
            let rest = &html[start..];
            let Some(end) = rest.find("</script>") else {
                break;
            };
            search_from = start + end + "</script>".len();
            let Ok(ld) = serde_json::from_str::<serde_json::Value>(rest[..end].trim()) else {
                continue;
            };
            let agg = &ld["aggregateRating"];
            let rating = agg["ratingValue"]
                .as_f64()
                .map(|v| format!("{v:.1}"))
                .or_else(|| agg["ratingValue"].as_str().map(str::trim).filter(|s| !s.is_empty()).map(str::to_owned));
            let votes = agg["ratingCount"]
                .as_u64()
                .map(|n| n.to_string())
                .or_else(|| agg["ratingCount"].as_str().map(str::trim).filter(|s| !s.is_empty()).map(str::to_owned));
            if rating.is_some() {
                return (rating, votes);
            }
        }
        // Fallback: parse aggregateRating directly from embedded page JSON (__NEXT_DATA__).
        let agg_marker = r#""aggregateRating":{"#;
        if let Some(pos) = html.find(agg_marker) {
            let slice = &html[pos + agg_marker.len()..html.len().min(pos + agg_marker.len() + 240)];
            if let Some(rv_pos) = slice.find(r#""ratingValue":"#) {
                let rv_tail = &slice[rv_pos + r#""ratingValue":"#.len()..];
                let num_str: String = rv_tail
                    .chars()
                    .skip_while(|c| c.is_whitespace() || *c == '"')
                    .take_while(|c| c.is_ascii_digit() || *c == '.')
                    .collect();
                if let Ok(v) = num_str.parse::<f64>()
                    && (1.0..=10.0).contains(&v)
                {
                    return (Some(format!("{v:.1}")), None);
                }
            }
        }
        // HTTP 200 returned cleanly without aggregateRating; skip redundant mobile fetch.
        return (None, None);
    }
    (None, None)
}

struct TmdbDetailInfo {
    media_label: Option<String>,
    genres: Option<String>,
    network: Option<String>,
    tmdb_rating: Option<String>,
    overview: Option<String>,
}

fn fetch_tmdb_detail_info(token: &str, provider_id: u64, is_series: bool) -> Option<TmdbDetailInfo> {
    let route = if is_series { "tv" } else { "movie" };
    let mut url = format!("https://api.themoviedb.org/3/{route}/{provider_id}?language=tr-TR");
    let is_v3_key = token.len() == 32 && token.bytes().all(|b| b.is_ascii_hexdigit());
    let auth_header;
    let headers: Vec<(&str, &str)> = if is_v3_key {
        url.push_str(&format!("&api_key={token}"));
        vec![("Accept", "application/json")]
    } else {
        auth_header = format!("Bearer {token}");
        vec![("Accept", "application/json"), ("Authorization", &auth_header)]
    };
    let resp = crate::winhttp::https_get(&url, &["api.themoviedb.org"], &headers, 8_000, 512 * 1024).ok()?;
    if resp.status != 200 {
        return None;
    }
    let val: serde_json::Value = serde_json::from_slice(&resp.body).ok()?;
    let genre_ids: Vec<u64> = val["genres"]
        .as_array()
        .map(|arr| arr.iter().filter_map(|g| g["id"].as_u64()).collect())
        .unwrap_or_default();
    let genre_names: Vec<String> = val["genres"]
        .as_array()
        .map(|arr| {
            arr.iter()
                .filter_map(|g| g["name"].as_str().map(str::trim).filter(|s| !s.is_empty()).map(str::to_owned))
                .take(4)
                .collect()
        })
        .unwrap_or_default();
    let genres = (!genre_names.is_empty()).then(|| genre_names.join(", "));
    let network = if is_series {
        val["networks"]
            .as_array()
            .and_then(|arr| arr.first())
            .and_then(|n| n["name"].as_str())
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(str::to_owned)
    } else {
        val["production_companies"]
            .as_array()
            .and_then(|arr| arr.first())
            .and_then(|n| n["name"].as_str())
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(str::to_owned)
    };
    let tmdb_rating = val["vote_average"]
        .as_f64()
        .filter(|r| *r > 0.0)
        .map(|r| format!("{r:.1}"));
    let mut overview = val["overview"]
        .as_str()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_owned);
    if overview.is_none() {
        let mut en_url = format!("https://api.themoviedb.org/3/{route}/{provider_id}?language=en-US");
        if is_v3_key {
            en_url.push_str(&format!("&api_key={token}"));
        }
        if let Ok(en_resp) = crate::winhttp::https_get(&en_url, &["api.themoviedb.org"], &headers, 8_000, 512 * 1024)
            && en_resp.status == 200
            && let Ok(en_val) = serde_json::from_slice::<serde_json::Value>(&en_resp.body)
        {
            overview = en_val["overview"]
                .as_str()
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(str::to_owned);
        }
    }
    let has_doc = genre_ids.contains(&99);
    let has_anim = genre_ids.contains(&16);
    let media_label = if is_series {
        let t = val["type"].as_str().unwrap_or("");
        let status = val["status"].as_str().unwrap_or("");
        let num_seasons = val["number_of_seasons"].as_u64().unwrap_or(0);
        let num_episodes = val["number_of_episodes"].as_u64().unwrap_or(0);
        let is_mini_like = t.eq_ignore_ascii_case("Miniseries")
            || ((status.eq_ignore_ascii_case("Ended") || status.eq_ignore_ascii_case("Canceled"))
                && num_seasons == 1
                && (1..=10).contains(&num_episodes));
        if is_mini_like {
            Some(if has_doc { "Belgesel" } else { "Mini Dizi" }.to_owned())
        } else if t.eq_ignore_ascii_case("Documentary") || has_doc {
            Some("Belgesel".to_owned())
        } else if t.eq_ignore_ascii_case("Reality") {
            Some("Reality".to_owned())
        } else if t.eq_ignore_ascii_case("Talk Show") {
            Some("Talk Show".to_owned())
        } else if t.eq_ignore_ascii_case("News") {
            Some("Haber".to_owned())
        } else if has_anim {
            Some("Animasyon Dizi".to_owned())
        } else {
            Some("Dizi".to_owned())
        }
    } else if has_doc {
        Some("Belgesel".to_owned())
    } else if has_anim {
        Some("Animasyon Film".to_owned())
    } else {
        Some("Film".to_owned())
    };
    Some(TmdbDetailInfo {
        media_label,
        genres,
        network,
        tmdb_rating,
        overview,
    })
}

#[derive(Clone, Debug, serde::Serialize)]
#[serde(rename_all = "camelCase")]
pub struct TmdbQuickDetailDto {
    pub media_label: Option<String>,
    pub genres: Option<String>,
    pub network: Option<String>,
    pub tmdb_rating: Option<String>,
    pub overview: Option<String>,
}

#[tauri::command]
pub async fn fetch_tmdb_quick_detail<R: Runtime>(
    app: AppHandle<R>,
    provider_id: u64,
    kind: String,
) -> Result<Option<TmdbQuickDetailDto>, AppError> {
    let tmdb_token = load_tmdb_token(&app).ok();
    let Some(tok) = tmdb_token else {
        return Ok(None);
    };
    let is_series = kind != "Film";
    let res = tauri::async_runtime::spawn_blocking(move || {
        fetch_tmdb_detail_info(&tok, provider_id, is_series).map(|d| TmdbQuickDetailDto {
            media_label: d.media_label,
            genres: d.genres,
            network: d.network,
            tmdb_rating: d.tmdb_rating,
            overview: d.overview,
        })
    })
    .await
    .map_err(|_| err(ErrorCode::Internal, "TMDB detay bilgisi alınamadı."))?;
    Ok(res)
}

#[tauri::command]
pub fn open_imdb_page(imdb_id: String) -> Result<(), AppError> {
    let trimmed = imdb_id.trim();
    if !trimmed.starts_with("tt")
        || trimmed.len() < 6
        || trimmed.len() > 16
        || !trimmed[2..].bytes().all(|b| b.is_ascii_digit())
    {
        return Err(err(ErrorCode::InvalidInput, "Geçersiz IMDb kimliği."));
    }
    let url = format!("https://www.imdb.com/title/{trimmed}/");
    std::process::Command::new("explorer.exe")
        .arg(&url)
        .spawn()
        .map_err(|_| err(ErrorCode::Io, "IMDb sayfası açılamadı."))?;
    Ok(())
}

#[tauri::command]
pub async fn enrich_poster_metadata<R: Runtime>(
    app: AppHandle<R>,
    state: State<'_, PosterIconState>,
    overview: Option<String>,
    imdb_id: Option<String>,
    provider: Option<String>,
    provider_id: Option<u64>,
    kind: Option<String>,
) -> Result<EnrichedPosterMetadataDto, AppError> {
    let clean_overview = overview.unwrap_or_default().trim().to_owned();
    let clean_imdb = imdb_id
        .map(|s| s.trim().to_owned())
        .filter(|s| s.starts_with("tt") && s.len() >= 6);
    let cache_key = format!(
        "{}:{}:{}:{}",
        provider.as_deref().unwrap_or(""),
        provider_id.unwrap_or(0),
        clean_imdb.as_deref().unwrap_or(""),
        clean_overview.chars().take(64).collect::<String>()
    );
    if let Ok(cache) = state.enrichment_cache.lock() {
        if let Some(hit) = cache.get(&cache_key) {
            return Ok(hit.clone());
        }
    }

    let tmdb_token = load_tmdb_token(&app).ok();
    let omdb_key = load_omdb_token_optional(&app);
    let is_series = kind.as_deref() != Some("Film");

    let enriched = tauri::async_runtime::spawn_blocking(move || {
        let is_tmdb = provider.as_deref() == Some("tmdb");
        let (resolved_imdb, detail_info, translated) = std::thread::scope(|scope| {
            let tok = tmdb_token.as_deref();
            let imdb_handle = scope.spawn(move || {
                if let Some(id) = clean_imdb {
                    return Some(id);
                }
                if is_tmdb
                    && let (Some(t), Some(pid)) = (tok, provider_id)
                {
                    return fetch_tmdb_imdb_id(t, pid, is_series);
                }
                None
            });
            let detail_handle = scope.spawn(move || {
                if is_tmdb
                    && let (Some(t), Some(pid)) = (tok, provider_id)
                {
                    return fetch_tmdb_detail_info(t, pid, is_series);
                }
                None
            });
            let overview_ref = clean_overview.as_str();
            let translate_handle = scope.spawn(move || translate_overview_to_tr(overview_ref));
            (
                imdb_handle.join().unwrap_or(None),
                detail_handle.join().unwrap_or(None),
                translate_handle.join().unwrap_or(None),
            )
        });
        let rating_res = resolved_imdb
            .as_deref()
            .map(|id| fetch_imdb_rating_by_id(id, omdb_key.as_deref()))
            .unwrap_or((None, None));

        let final_overview = translated.or_else(|| {
            detail_info
                .as_ref()
                .and_then(|d| d.overview.as_deref())
                .and_then(|o| translate_overview_to_tr(o).or_else(|| Some(o.to_owned())))
        });
        EnrichedPosterMetadataDto {
            imdb_id: resolved_imdb,
            imdb_rating: rating_res.0,
            imdb_votes: rating_res.1,
            translated_overview: final_overview,
            media_label: detail_info.as_ref().and_then(|d| d.media_label.clone()),
            genres: detail_info.as_ref().and_then(|d| d.genres.clone()),
            network: detail_info.as_ref().and_then(|d| d.network.clone()),
            tmdb_rating: detail_info.as_ref().and_then(|d| d.tmdb_rating.clone()),
        }
    })
    .await
    .map_err(|_| err(ErrorCode::Internal, "Yapım bilgileri zenginleştirilemedi."))?;

    if let Ok(mut cache) = state.enrichment_cache.lock() {
        if cache.len() > 64 {
            cache.clear();
        }
        cache.insert(cache_key, enriched.clone());
    }
    Ok(enriched)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn infers_clean_show_query_and_year_from_folder_name() {
        assert_eq!(
            infer_query_and_year("Breaking.Bad.S01 (2008)"),
            ("Breaking Bad".to_owned(), "2008".to_owned())
        );
        assert_eq!(
            infer_query_and_year("Inception (2010)"),
            ("Inception".to_owned(), "2010".to_owned())
        );
    }

    #[test]
    fn wraps_png_into_valid_ico_header_and_builds_utf16_ini() {
        let fake_png = [
            0x89, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A,
            0, 0, 0, 13, b'I', b'H', b'D', b'R',
            0, 0, 1, 0, 0, 0, 1, 0,
        ];
        let ico = wrap_png_as_ico(&fake_png).unwrap();
        assert_eq!(ico.len(), 22 + fake_png.len());
        assert_eq!(&ico[0..6], &[0, 0, 1, 0, 1, 0]);
        let ini = build_desktop_ini(None).unwrap();
        assert!(ini.starts_with(&[0xFF, 0xFE]));
        let decoded = decode_ini_text(&ini).unwrap();
        assert!(decoded.contains("IconResource=.mediasist-poster.ico,0"));
    }
}
