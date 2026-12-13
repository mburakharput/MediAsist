//! Component discovery, status reporting and opt-in hash-pinned ZIP staging.
//! Mirrors `MedyaBilesenGorunum.py`, `MedyaBilesenPinleri.py` and `MedyaBilesenKurulumu.py`.

use super::{
    GroupStatus, ToolGroup, ToolOrigin,
    remux::{hex_encode, sha256_bytes, sha256_file},
    tools::{MediaTool, ToolDiscovery},
    versions::check_tool_group,
};
use flate2::read::DeflateDecoder;
use regex::Regex;
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, HashSet},
    fs::{self, OpenOptions},
    io::{Read, Write},
    path::{Path, PathBuf},
    sync::atomic::AtomicBool,
    time::Duration,
};

pub const MAX_DOWNLOAD_BYTES: u64 = 512 * 1024 * 1024;
pub const MAX_UNPACKED_BYTES: u64 = 1024 * 1024 * 1024;
pub const MAX_FILES: usize = 48;
pub const MANAGED_MARKER: &str = ".mediasist-managed.json";

const APPROVED_HOSTS: &[&str] = &[
    "www.gyan.dev",
    "mkvtoolnix.download",
    "downloads.sourceforge.net",
];
const RELEASE_PREFIXES: &[&str] = &[
    "/mburakharput/Software-Releases/releases/download/",
    "/mburakharput/uygulama-guncellemeleri/releases/download/", // historical name of the same repository
];

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SingleToolStatus {
    pub name: String,
    pub path: Option<String>,
    pub origin: Option<String>,
    pub present: bool,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ComponentGroupReport {
    pub group: String,
    pub status: String,
    pub tools: Vec<SingleToolStatus>,
}

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct MediaComponentsSummary {
    pub schema_version: u32,
    pub groups: Vec<ComponentGroupReport>,
    pub all_compatible: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub native_player: Option<crate::native_player::NativePlayerEngineDto>,
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ComponentInstallResult {
    pub component: String,
    pub status: String,
    pub version: String,
    pub directory: String,
}

#[derive(Clone, Debug)]
pub struct ComponentStagingPlan {
    pub url: Option<String>,
    pub sha256: String,
    pub files: BTreeMap<String, String>,
    pub minimum_version: String,
}

#[derive(Debug, PartialEq, Eq)]
pub enum ComponentInstallError {
    ApprovalRequired,
    UnknownComponent,
    UnapprovedUrl,
    InvalidPlan(&'static str),
    UnmanagedDestination,
    InvalidArchive(&'static str),
    HashMismatch(&'static str),
    IncompatibleComponent,
    Io(String),
}

pub fn pinned_files(group: &str) -> Option<BTreeMap<String, String>> {
    let entries: &[(&str, &str)] = match group {
        "ffmpeg" => &[
            ("ffmpeg.exe", "589e50b766d251afdf181dd664d40bd94407e200b019989fd7468c7d118a28d0"),
            ("ffprobe.exe", "02264dfa4f56baaa31e443ece8aa16d397f6b008200e7fd184d22b9009e75fd3"),
            ("LICENSE", "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903"),
            ("README.txt", "e7db34704804ed8844e837714eebbf843ca0a499555541df9e47fa2cc033dcb1"),
        ],
        "mkvtoolnix" => &[
            ("COPYING.txt", "8177f97513213526df2cf6184d8ff986c675afb514d4e68a404010521b880643"),
            ("mkvextract.exe", "a7e8b7358c743cbd4d5261ff0d09b1ae0538a5825266a31110c00d978ae36403"),
            ("mkvmerge.exe", "e66056a12f5b99a43c37f11374a0b08648a1cef7a0c99e0c15786e95abfc5ddd"),
            ("mkvpropedit.exe", "ab06c9f72e58970a584f20231d6676886f95732c8c0f251a22d9f9ccf1542fd2"),
            ("README.txt", "ba76771241836f2962fc4d6d6d0f758471822cf3a4c1fbaf9cf2c7cf1b2b27ef"),
            ("licenses--Boost-1.0.txt", "c9bff75738922193e67fa726fa225535870d2aa1059f91452c411736284ad566"),
            ("licenses--CC-BY-3.0.txt", "e6bc9e9c474700b708f568bac9e5a8a9bcb2b1dad53442f5ba449fcb848b8e76"),
            ("licenses--LGPL-2.1.txt", "dc626520dcd53a22f727af3ee42c770e56c97a64fe3adb063799d8ab032fe551"),
            ("licenses--LGPL-3.0.txt", "da7eabb7bafdf7d3ae5e9f223aa5bdc1eece45ac569dc21b3b037520b4464768"),
            ("licenses--nlohmann-json-MIT.txt", "50be9457e5c9faaba5e60d9c73f8eabe9e0737a2d9c3e58357d856661862c18e"),
            ("licenses--pugixml-MIT.txt", "ee495f34aeff0c578a99f3350a2050d4e5860d27b2004c03c384a594fa2b0a7a"),
            ("licenses--QtWaitingSpinner-MIT.txt", "8068e9fe38aed477c935df18d6b0d234b8e938e530ea182fb262e970e8824f6c"),
        ],
        "7zip" => &[
            ("7z.dll", "500db9eb17f3c21b729ba41dd02ecfe1823da05028c7e4ba129084cc74cc364e"),
            ("7z.exe", "dc0493429fe28136fcb177a0e77c9875cbb3b0bff5f2f8eeba4df302e98cef76"),
            ("License.txt", "519ac0a4bded9c18ea02e0afb71f663d8c47373bd9facd3ac96a79f51d77765d"),
            ("readme.txt", "de4a45e9dcdabfd21e5e0e31e29079998f216db15079217b6160e92b1c151e40"),
        ],
        _ => return None,
    };
    Some(
        entries
            .iter()
            .map(|&(k, v)| (k.to_owned(), v.to_owned()))
            .collect(),
    )
}

pub fn minimum_version_pin(group: &str) -> Option<&'static str> {
    match group {
        "ffmpeg" => Some("9.0"),
        "mkvtoolnix" => Some("103.0"),
        "7zip" => Some("26.06"),
        _ => None,
    }
}

pub fn required_group_files(group: &str) -> Option<(&'static [&'static str], ToolGroup)> {
    match group {
        "ffmpeg" => Some((&["ffmpeg.exe", "ffprobe.exe"], ToolGroup::Ffmpeg)),
        "mkvtoolnix" => Some((
            &["mkvmerge.exe", "mkvpropedit.exe", "mkvextract.exe"],
            ToolGroup::MkvToolNix,
        )),
        "7zip" => Some((&["7z.exe", "7z.dll"], ToolGroup::SevenZip)),
        _ => None,
    }
}

fn is_hex64(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

fn is_safe_component_filename(name: &str) -> bool {
    let re = Regex::new(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,119}$").expect("valid static regex");
    name != "." && name != ".." && !name.starts_with('.') && re.is_match(name)
}

/// Mirrors `MedyaBilesenKurulumu.py::_approved_url`.
pub fn is_approved_component_url(url: &str, redirect: bool) -> bool {
    let Some(rest) = url.strip_prefix("https://") else {
        return false;
    };
    if rest.contains('#') {
        return false;
    }
    let (authority, path_and_query) = match rest.find('/') {
        Some(idx) => (&rest[..idx], &rest[idx..]),
        None => return false,
    };
    if authority.is_empty() || authority.contains('@') {
        return false;
    }
    let host = if let Some((h, port)) = authority.split_once(':') {
        if port != "443" {
            return false;
        }
        h.to_ascii_lowercase()
    } else {
        authority.to_ascii_lowercase()
    };
    let (path, has_query) = match path_and_query.split_once('?') {
        Some((p, _)) => (p, true),
        None => (path_and_query, false),
    };
    if path.is_empty() {
        return false;
    }
    if redirect
        && (host == "release-assets.githubusercontent.com"
            || host == "objects.githubusercontent.com")
    {
        return true;
    }
    if has_query || !path.to_ascii_lowercase().ends_with(".zip") {
        return false;
    }
    if host == "github.com" {
        let Some(suffix) = RELEASE_PREFIXES.iter().find_map(|prefix| path.strip_prefix(*prefix)) else {
            return false;
        };
        let parts: Vec<&str> = suffix.split('/').collect();
        if parts.len() != 2 || parts.iter().any(|p| p.is_empty()) {
            return false;
        }
        let tag_re = Regex::new(r"^[A-Za-z0-9._-]{1,120}$").unwrap();
        let file_re = Regex::new(r"(?i)^[A-Za-z0-9._-]{1,160}\.zip$").unwrap();
        return tag_re.is_match(parts[0]) && file_re.is_match(parts[1]);
    }
    APPROVED_HOSTS.contains(&host.as_str()) || host.ends_with(".dl.sourceforge.net")
}

fn is_reparse_or_symlink(path: &Path) -> bool {
    let Ok(meta) = fs::symlink_metadata(path) else {
        return false;
    };
    if meta.file_type().is_symlink() {
        return true;
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x0400;
        if (meta.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT) != 0 {
            return true;
        }
    }
    false
}

pub fn validate_staging_plan<'a>(
    group: &str,
    plan: &'a ComponentStagingPlan,
    local: bool,
) -> Result<&'a BTreeMap<String, String>, ComponentInstallError> {
    let (required, _) =
        required_group_files(group).ok_or(ComponentInstallError::UnknownComponent)?;
    if !local {
        let Some(ref url) = plan.url else {
            return Err(ComponentInstallError::UnapprovedUrl);
        };
        if !is_approved_component_url(url, false) {
            return Err(ComponentInstallError::UnapprovedUrl);
        }
    }
    if !is_hex64(&plan.sha256) {
        return Err(ComponentInstallError::InvalidPlan(
            "Arşiv SHA-256 eksik veya geçersiz",
        ));
    }
    if plan.files.is_empty() || plan.files.len() > MAX_FILES {
        return Err(ComponentInstallError::InvalidPlan(
            "Beklenen dosya listesi geçersiz",
        ));
    }
    for &req in required {
        if !plan.files.contains_key(req) {
            return Err(ComponentInstallError::InvalidPlan(
                "Gerekli medya araçları katalogda eksik",
            ));
        }
    }
    let mut folded = HashSet::new();
    for (name, digest) in &plan.files {
        if !is_safe_component_filename(name)
            || !folded.insert(name.to_lowercase())
            || !is_hex64(digest)
        {
            return Err(ComponentInstallError::InvalidPlan(
                "Güvenli olmayan dosya adı veya SHA-256",
            ));
        }
    }
    if plan.minimum_version.trim().is_empty() {
        return Err(ComponentInstallError::InvalidPlan("Asgari sürüm belirtilmeli"));
    }
    Ok(&plan.files)
}

/// Mirrors `MedyaBilesenKurulumu.py::_managed_destination`.
pub fn is_managed_destination(destination: &Path, group: &str) -> bool {
    if is_reparse_or_symlink(destination) {
        return false;
    }
    if !destination.exists() {
        return true;
    }
    if !destination.is_dir() {
        return false;
    }
    let marker = destination.join(MANAGED_MARKER);
    if is_reparse_or_symlink(&marker) || !marker.is_file() {
        return false;
    }
    let Some((required, _)) = required_group_files(group) else {
        return false;
    };
    let Ok(raw) = fs::read_to_string(&marker) else {
        return false;
    };
    let Ok(val) = serde_json::from_str::<serde_json::Value>(&raw) else {
        return false;
    };
    if val.get("schema").and_then(|v| v.as_u64()) != Some(1)
        || val.get("managed_by").and_then(|v| v.as_str()) != Some("MediAsist")
        || val.get("component").and_then(|v| v.as_str()) != Some(group)
    {
        return false;
    }
    let Some(files_obj) = val.get("files").and_then(|v| v.as_object()) else {
        return false;
    };
    for &req in required {
        if !files_obj.contains_key(req) {
            return false;
        }
    }
    let Ok(dir_iter) = fs::read_dir(destination) else {
        return false;
    };
    let mut actual_names = HashSet::new();
    for entry in dir_iter {
        let Ok(e) = entry else {
            return false;
        };
        let Ok(name) = e.file_name().into_string() else {
            return false;
        };
        actual_names.insert(name);
    }
    let mut expected_names: HashSet<String> = files_obj.keys().cloned().collect();
    expected_names.insert(MANAGED_MARKER.to_owned());
    if actual_names != expected_names {
        return false;
    }

    for (name, expected_val) in files_obj {
        let Some(expected_hash) = expected_val.as_str() else {
            return false;
        };
        if !is_safe_component_filename(name) || !is_hex64(expected_hash) {
            return false;
        }
        let target = destination.join(name);
        if is_reparse_or_symlink(&target) || !target.is_file() {
            return false;
        }
        let Ok(actual_hash) = sha256_file(&target) else {
            return false;
        };
        if actual_hash != expected_hash {
            return false;
        }
    }
    true
}

#[derive(Debug)]
struct ZipCentralEntry {
    name: String,
    method: u16,
    crc32: u32,
    compressed_size: u64,
    uncompressed_size: u64,
    external_attr: u32,
    local_header_offset: u64,
}

fn parse_zip_central_directory(bytes: &[u8]) -> Result<Vec<ZipCentralEntry>, ComponentInstallError> {
    if bytes.len() < 22 {
        return Err(ComponentInstallError::InvalidArchive("Geçersiz ZIP arşivi"));
    }
    // Locate End of Central Directory (EOCD) signature 0x06054b50 within last 65557 bytes
    let search_start = bytes.len().saturating_sub(22 + 65535);
    let mut eocd_pos = None;
    for pos in (search_start..=bytes.len() - 22).rev() {
        if &bytes[pos..pos + 4] == b"PK\x05\x06" {
            let comment_len = u16::from_le_bytes([bytes[pos + 20], bytes[pos + 21]]) as usize;
            if pos + 22 + comment_len == bytes.len() {
                eocd_pos = Some(pos);
                break;
            }
        }
    }
    let eocd = eocd_pos.ok_or(ComponentInstallError::InvalidArchive("ZIP dizini okunamadı"))?;
    let total_entries = u16::from_le_bytes([bytes[eocd + 10], bytes[eocd + 11]]) as usize;
    let cd_size = u32::from_le_bytes([
        bytes[eocd + 12],
        bytes[eocd + 13],
        bytes[eocd + 14],
        bytes[eocd + 15],
    ]) as usize;
    let cd_offset = u32::from_le_bytes([
        bytes[eocd + 16],
        bytes[eocd + 17],
        bytes[eocd + 18],
        bytes[eocd + 19],
    ]) as usize;

    if cd_offset.saturating_add(cd_size) > eocd || total_entries > MAX_FILES {
        return Err(ComponentInstallError::InvalidArchive("ZIP dizin sınırları geçersiz"));
    }

    let mut entries = Vec::with_capacity(total_entries);
    let mut cursor = cd_offset;
    for _ in 0..total_entries {
        if cursor + 46 > cd_offset + cd_size || &bytes[cursor..cursor + 4] != b"PK\x01\x02" {
            return Err(ComponentInstallError::InvalidArchive("Bozuk ZIP merkezi dizin kaydı"));
        }
        let flags = u16::from_le_bytes([bytes[cursor + 8], bytes[cursor + 9]]);
        if (flags & 0x01) != 0 {
            return Err(ComponentInstallError::InvalidArchive("Şifreli ZIP desteklenmez"));
        }
        let method = u16::from_le_bytes([bytes[cursor + 10], bytes[cursor + 11]]);
        let crc32 = u32::from_le_bytes([
            bytes[cursor + 16],
            bytes[cursor + 17],
            bytes[cursor + 18],
            bytes[cursor + 19],
        ]);
        let compressed_size = u32::from_le_bytes([
            bytes[cursor + 20],
            bytes[cursor + 21],
            bytes[cursor + 22],
            bytes[cursor + 23],
        ]) as u64;
        let uncompressed_size = u32::from_le_bytes([
            bytes[cursor + 24],
            bytes[cursor + 25],
            bytes[cursor + 26],
            bytes[cursor + 27],
        ]) as u64;
        let name_len = u16::from_le_bytes([bytes[cursor + 28], bytes[cursor + 29]]) as usize;
        let extra_len = u16::from_le_bytes([bytes[cursor + 30], bytes[cursor + 31]]) as usize;
        let comment_len = u16::from_le_bytes([bytes[cursor + 32], bytes[cursor + 33]]) as usize;
        let external_attr = u32::from_le_bytes([
            bytes[cursor + 38],
            bytes[cursor + 39],
            bytes[cursor + 40],
            bytes[cursor + 41],
        ]);
        let local_header_offset = u32::from_le_bytes([
            bytes[cursor + 42],
            bytes[cursor + 43],
            bytes[cursor + 44],
            bytes[cursor + 45],
        ]) as u64;

        let header_end = cursor + 46 + name_len + extra_len + comment_len;
        if header_end > cd_offset + cd_size {
            return Err(ComponentInstallError::InvalidArchive("Bozuk ZIP dosya adı alanı"));
        }
        let name = std::str::from_utf8(&bytes[cursor + 46..cursor + 46 + name_len])
            .map_err(|_| ComponentInstallError::InvalidArchive("ZIP dosya adı UTF-8 değil"))?
            .to_owned();

        entries.push(ZipCentralEntry {
            name,
            method,
            crc32,
            compressed_size,
            uncompressed_size,
            external_attr,
            local_header_offset,
        });
        cursor = header_end;
    }

    if cursor != cd_offset + cd_size {
        return Err(ComponentInstallError::InvalidArchive("ZIP dizininde artık veri var"));
    }

    Ok(entries)
}

fn extract_verified_zip_entries(
    archive_bytes: &[u8],
    expected_files: &BTreeMap<String, String>,
    extracted_dir: &Path,
) -> Result<(), ComponentInstallError> {
    let entries = parse_zip_central_directory(archive_bytes)?;
    if entries.len() != expected_files.len() {
        return Err(ComponentInstallError::InvalidArchive(
            "Arşivde beklenmeyen dosya var",
        ));
    }

    let mut seen_folded = HashSet::new();
    let mut total_unpacked: u64 = 0;

    for entry in &entries {
        let unix_mode = (entry.external_attr >> 16) & 0o170000;
        let is_symlink = unix_mode == 0o120000;
        let is_dir = entry.name.ends_with('/') || unix_mode == 0o040000;

        let Some(expected_sha) = expected_files.get(&entry.name) else {
            return Err(ComponentInstallError::InvalidArchive(
                "Arşivde geçersiz veya beklenmeyen dosya",
            ));
        };
        if is_dir || is_symlink || !seen_folded.insert(entry.name.to_lowercase()) {
            return Err(ComponentInstallError::InvalidArchive(
                "Arşivde geçersiz veya tekrarlanan dosya",
            ));
        }

        total_unpacked = total_unpacked.saturating_add(entry.uncompressed_size);
        if total_unpacked > MAX_UNPACKED_BYTES {
            return Err(ComponentInstallError::InvalidArchive(
                "Açılarak büyüyen arşiv boyut sınırını aştı",
            ));
        }

        let lh = entry.local_header_offset as usize;
        if lh + 30 > archive_bytes.len() || &archive_bytes[lh..lh + 4] != b"PK\x03\x04" {
            return Err(ComponentInstallError::InvalidArchive("Bozuk ZIP yerel başlığı"));
        }
        let lh_name_len = u16::from_le_bytes([archive_bytes[lh + 26], archive_bytes[lh + 27]]) as usize;
        let lh_extra_len = u16::from_le_bytes([archive_bytes[lh + 28], archive_bytes[lh + 29]]) as usize;
        let data_start = lh + 30 + lh_name_len + lh_extra_len;
        let data_end = data_start.saturating_add(entry.compressed_size as usize);
        if data_end > archive_bytes.len() {
            return Err(ComponentInstallError::InvalidArchive("ZIP sıkıştırılmış veri sınırı aşıldı"));
        }
        let compressed_slice = &archive_bytes[data_start..data_end];

        let target_path = extracted_dir.join(&entry.name);
        let mut dst = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&target_path)
            .map_err(|e| ComponentInstallError::Io(e.to_string()))?;

        let mut sha = Sha256::new();
        let mut crc = crc32fast::Hasher::new();
        let mut written: u64 = 0;

        let mut copy_stream = |reader: &mut dyn Read| -> Result<(), ComponentInstallError> {
            let mut buf = [0u8; 64 * 1024];
            loop {
                let n = reader
                    .read(&mut buf)
                    .map_err(|_| ComponentInstallError::InvalidArchive("ZIP açma hatası"))?;
                if n == 0 {
                    break;
                }
                written += n as u64;
                if written > entry.uncompressed_size || written > MAX_UNPACKED_BYTES {
                    return Err(ComponentInstallError::InvalidArchive("Arşivde hatalı boyut"));
                }
                sha.update(&buf[..n]);
                crc.update(&buf[..n]);
                dst.write_all(&buf[..n])
                    .map_err(|e| ComponentInstallError::Io(e.to_string()))?;
            }
            Ok(())
        };

        match entry.method {
            0 => {
                let mut cursor = std::io::Cursor::new(compressed_slice);
                copy_stream(&mut cursor)?;
            }
            8 => {
                let mut decoder = DeflateDecoder::new(compressed_slice);
                copy_stream(&mut decoder)?;
            }
            _ => {
                return Err(ComponentInstallError::InvalidArchive(
                    "Desteklenmeyen ZIP sıkıştırma yöntemi",
                ));
            }
        }

        dst.flush()
            .and_then(|()| dst.sync_all())
            .map_err(|e| ComponentInstallError::Io(e.to_string()))?;

        if written != entry.uncompressed_size || crc.finalize() != entry.crc32 {
            return Err(ComponentInstallError::InvalidArchive(
                "ZIP CRC veya boyut doğrulaması başarısız",
            ));
        }
        let actual_sha = hex_encode(sha.finalize().as_slice());
        if &actual_sha != expected_sha {
            return Err(ComponentInstallError::HashMismatch(
                "Bileşen dosyası SHA-256 eşleşmiyor",
            ));
        }
    }

    Ok(())
}

/// Stage a hash-pinned ZIP archive into a MediAsist-managed component directory.
/// Mirrors `MedyaBilesenKurulumu.py::install_component`.
pub fn stage_component_archive<F>(
    group: &str,
    archive_path: &Path,
    plan: &ComponentStagingPlan,
    approved: bool,
    base_root: &Path,
    validator: Option<F>,
) -> Result<ComponentInstallResult, ComponentInstallError>
where
    F: FnOnce(&str, &Path, &str) -> Result<String, ComponentInstallError>,
{
    if !approved {
        return Err(ComponentInstallError::ApprovalRequired);
    }
    let expected_files = validate_staging_plan(group, plan, true)?;
    let (_, group_enum) =
        required_group_files(group).ok_or(ComponentInstallError::UnknownComponent)?;

    if is_reparse_or_symlink(archive_path) || !archive_path.is_file() {
        return Err(ComponentInstallError::InvalidArchive(
            "Seçilen ZIP güvenli bir yerel dosya değil",
        ));
    }
    let archive_meta =
        fs::metadata(archive_path).map_err(|e| ComponentInstallError::Io(e.to_string()))?;
    if archive_meta.len() > MAX_DOWNLOAD_BYTES {
        return Err(ComponentInstallError::InvalidArchive(
            "İndirme boyut sınırı aşıldı",
        ));
    }

    if is_reparse_or_symlink(base_root) {
        return Err(ComponentInstallError::UnmanagedDestination);
    }
    fs::create_dir_all(base_root).map_err(|e| ComponentInstallError::Io(e.to_string()))?;
    if is_reparse_or_symlink(base_root) {
        return Err(ComponentInstallError::UnmanagedDestination);
    }

    let destination = base_root.join(group);
    if !is_managed_destination(&destination, group) {
        return Err(ComponentInstallError::UnmanagedDestination);
    }

    let archive_bytes =
        fs::read(archive_path).map_err(|e| ComponentInstallError::Io(e.to_string()))?;
    let archive_sha = sha256_bytes(&archive_bytes);
    if archive_sha != plan.sha256 {
        return Err(ComponentInstallError::HashMismatch("Arşiv SHA-256 eşleşmiyor"));
    }

    let now_nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let stage_root = base_root.join(format!(".mediasist-stage-{now_nanos:x}"));
    let extracted = stage_root.join("verified");
    fs::create_dir_all(&extracted).map_err(|e| ComponentInstallError::Io(e.to_string()))?;

    let result = (|| -> Result<ComponentInstallResult, ComponentInstallError> {
        extract_verified_zip_entries(&archive_bytes, expected_files, &extracted)?;

        let version = if let Some(custom_validator) = validator {
            custom_validator(group, &extracted, &plan.minimum_version)?
        } else {
            let cancel = AtomicBool::new(false);
            let min_parsed = super::ToolVersion::parse(&plan.minimum_version);
            match check_tool_group(
                group_enum,
                &extracted,
                min_parsed,
                Duration::from_secs(10),
                &cancel,
            ) {
                GroupStatus::Compatible(versions) => versions
                    .first()
                    .map(|(_, v)| v.display_short())
                    .unwrap_or_else(|| plan.minimum_version.clone()),
                _ => return Err(ComponentInstallError::IncompatibleComponent),
            }
        };

        let marker_payload = serde_json::json!({
            "archive_sha256": plan.sha256,
            "component": group,
            "files": expected_files,
            "managed_by": "MediAsist",
            "schema": 1,
        });
        let marker_bytes = serde_json::to_vec(&marker_payload)
            .map_err(|e| ComponentInstallError::Io(e.to_string()))?;
        fs::write(extracted.join(MANAGED_MARKER), marker_bytes)
            .map_err(|e| ComponentInstallError::Io(e.to_string()))?;

        let backup = stage_root.join("previous");
        let had_previous = destination.exists();
        if had_previous {
            fs::rename(&destination, &backup)
                .map_err(|e| ComponentInstallError::Io(e.to_string()))?;
        }
        if let Err(e) = fs::rename(&extracted, &destination) {
            if had_previous && !destination.exists() {
                let _ = fs::rename(&backup, &destination);
            }
            return Err(ComponentInstallError::Io(e.to_string()));
        }

        Ok(ComponentInstallResult {
            component: group.to_owned(),
            status: "installed".to_owned(),
            version,
            directory: destination.to_string_lossy().replace('\\', "/"),
        })
    })();

    let _ = fs::remove_dir_all(&stage_root);
    result
}

/// Mirrors `MedyaBilesenKurulumu.py::install_local_reviewed`.
pub fn install_local_reviewed_zip(
    group: &str,
    zip_path: &Path,
    approved: bool,
    base_root: &Path,
) -> Result<ComponentInstallResult, ComponentInstallError> {
    if !approved {
        return Err(ComponentInstallError::ApprovalRequired);
    }
    let files = pinned_files(group).ok_or(ComponentInstallError::UnknownComponent)?;
    let min_ver = minimum_version_pin(group)
        .ok_or(ComponentInstallError::UnknownComponent)?
        .to_owned();
    if !zip_path
        .extension()
        .is_some_and(|e| e.eq_ignore_ascii_case("zip"))
        || is_reparse_or_symlink(zip_path)
        || !zip_path.is_file()
    {
        return Err(ComponentInstallError::InvalidArchive("Seçilen ZIP dosyası geçersiz"));
    }
    let meta = fs::metadata(zip_path).map_err(|e| ComponentInstallError::Io(e.to_string()))?;
    if meta.len() > MAX_DOWNLOAD_BYTES {
        return Err(ComponentInstallError::InvalidArchive("Seçilen ZIP dosyası geçersiz"));
    }
    let sha256 =
        sha256_file(zip_path).map_err(|e| ComponentInstallError::Io(e.to_string()))?;
    let plan = ComponentStagingPlan {
        url: None,
        sha256,
        files,
        minimum_version: min_ver,
    };
    stage_component_archive::<fn(&str, &Path, &str) -> Result<String, ComponentInstallError>>(
        group, zip_path, &plan, true, base_root, None,
    )
}

pub fn check_components(
    bundled_root: &Path,
    development_roots: &[PathBuf],
) -> MediaComponentsSummary {
    let discovery = ToolDiscovery {
        bundled_root,
        development_roots,
        bundled_only: false,
    };

    let cancel = AtomicBool::new(false);
    let mut reports = Vec::new();
    let mut all_compatible = true;

    for (group_enum, group_name) in [
        (ToolGroup::Ffmpeg, "ffmpeg"),
        (ToolGroup::MkvToolNix, "mkvtoolnix"),
        (ToolGroup::SevenZip, "7zip"),
    ] {
        let members: &[MediaTool] = match group_enum {
            ToolGroup::Ffmpeg => &[MediaTool::Ffmpeg, MediaTool::Ffprobe],
            ToolGroup::MkvToolNix => &[
                MediaTool::Mkvmerge,
                MediaTool::Mkvpropedit,
                MediaTool::Mkvextract,
            ],
            ToolGroup::SevenZip => &[MediaTool::SevenZip],
        };

        let mut tool_statuses = Vec::new();
        let mut group_folder = None;

        for &t in members {
            let loc = discovery.find(t);
            let name = t.layout().1.to_owned();
            let (path_str, origin_str, present) = if let Some(l) = loc {
                if group_folder.is_none() {
                    group_folder = l.path.parent().map(|p| p.to_path_buf());
                }
                let o = match l.origin {
                    ToolOrigin::Bundled => "bundled",
                    ToolOrigin::Development => "development",
                };
                (
                    Some(l.path.to_string_lossy().replace('\\', "/")),
                    Some(o.to_owned()),
                    true,
                )
            } else {
                (None, None, false)
            };

            tool_statuses.push(SingleToolStatus {
                name,
                path: path_str,
                origin: origin_str,
                present,
            });
        }

        let status_desc = if let Some(folder) = group_folder {
            let res =
                check_tool_group(group_enum, &folder, None, Duration::from_secs(5), &cancel);
            match res {
                GroupStatus::Compatible(_) => "compatible".to_owned(),
                GroupStatus::Missing(missing) => {
                    all_compatible = false;
                    format!("missing: {}", missing.join(", "))
                }
                GroupStatus::TooOld { .. } => {
                    all_compatible = false;
                    "too_old".to_owned()
                }
                GroupStatus::VersionMismatch(_) => {
                    all_compatible = false;
                    "version_mismatch".to_owned()
                }
                GroupStatus::ProbeFailed { .. } => {
                    all_compatible = false;
                    "probe_failed".to_owned()
                }
            }
        } else {
            all_compatible = false;
            "missing".to_owned()
        };

        reports.push(ComponentGroupReport {
            group: group_name.to_owned(),
            status: status_desc,
            tools: tool_statuses,
        });
    }

    MediaComponentsSummary {
        schema_version: 1,
        groups: reports,
        all_compatible,
        native_player: Some(crate::native_player::detect_native_player_engine()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn build_stored_zip(entries: &[(&str, &[u8], u32)]) -> Vec<u8> {
        let mut out = Vec::new();
        let mut central = Vec::new();

        for &(name, data, unix_mode) in entries {
            let local_offset = out.len() as u32;
            let mut crc_hasher = crc32fast::Hasher::new();
            crc_hasher.update(data);
            let crc = crc_hasher.finalize();
            let size = data.len() as u32;
            let name_bytes = name.as_bytes();

            // Local file header
            out.extend_from_slice(b"PK\x03\x04");
            out.extend_from_slice(&20u16.to_le_bytes()); // version needed
            out.extend_from_slice(&0u16.to_le_bytes()); // flags
            out.extend_from_slice(&0u16.to_le_bytes()); // method 0 = stored
            out.extend_from_slice(&0u16.to_le_bytes()); // time
            out.extend_from_slice(&0u16.to_le_bytes()); // date
            out.extend_from_slice(&crc.to_le_bytes());
            out.extend_from_slice(&size.to_le_bytes());
            out.extend_from_slice(&size.to_le_bytes());
            out.extend_from_slice(&(name_bytes.len() as u16).to_le_bytes());
            out.extend_from_slice(&0u16.to_le_bytes()); // extra len
            out.extend_from_slice(name_bytes);
            out.extend_from_slice(data);

            // Central directory header
            let ext_attr = unix_mode << 16;
            central.extend_from_slice(b"PK\x01\x02");
            central.extend_from_slice(&20u16.to_le_bytes()); // version made by
            central.extend_from_slice(&20u16.to_le_bytes()); // version needed
            central.extend_from_slice(&0u16.to_le_bytes()); // flags
            central.extend_from_slice(&0u16.to_le_bytes()); // method
            central.extend_from_slice(&0u16.to_le_bytes()); // time
            central.extend_from_slice(&0u16.to_le_bytes()); // date
            central.extend_from_slice(&crc.to_le_bytes());
            central.extend_from_slice(&size.to_le_bytes());
            central.extend_from_slice(&size.to_le_bytes());
            central.extend_from_slice(&(name_bytes.len() as u16).to_le_bytes());
            central.extend_from_slice(&0u16.to_le_bytes()); // extra
            central.extend_from_slice(&0u16.to_le_bytes()); // comment
            central.extend_from_slice(&0u16.to_le_bytes()); // disk
            central.extend_from_slice(&0u16.to_le_bytes()); // internal attr
            central.extend_from_slice(&ext_attr.to_le_bytes());
            central.extend_from_slice(&local_offset.to_le_bytes());
            central.extend_from_slice(name_bytes);
        }

        let cd_offset = out.len() as u32;
        let cd_size = central.len() as u32;
        let count = entries.len() as u16;
        out.extend_from_slice(&central);

        // EOCD
        out.extend_from_slice(b"PK\x05\x06");
        out.extend_from_slice(&0u16.to_le_bytes());
        out.extend_from_slice(&0u16.to_le_bytes());
        out.extend_from_slice(&count.to_le_bytes());
        out.extend_from_slice(&count.to_le_bytes());
        out.extend_from_slice(&cd_size.to_le_bytes());
        out.extend_from_slice(&cd_offset.to_le_bytes());
        out.extend_from_slice(&0u16.to_le_bytes());
        out
    }

    #[test]
    fn enforces_approved_component_urls() {
        assert!(is_approved_component_url(
            "https://github.com/mburakharput/uygulama-guncellemeleri/releases/download/v1.0/ffmpeg.zip",
            false
        ));
        assert!(is_approved_component_url(
            "https://objects.githubusercontent.com/github-production-release-asset?sig=abc",
            true
        ));
        assert!(!is_approved_component_url(
            "http://www.gyan.dev/builds/ffmpeg.zip",
            false
        ));
        assert!(!is_approved_component_url(
            "https://evil.example.com/ffmpeg.zip",
            false
        ));
    }

    #[test]
    fn stages_hash_pinned_zip_and_protects_unmanaged_or_tampered_destinations() {
        let tmp = std::env::temp_dir().join(format!(
            "mediasist_comp_test_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        let exe_bytes = b"fake-7z-exe";
        let dll_bytes = b"fake-7z-dll";
        let zip_bytes = build_stored_zip(&[
            ("7z.exe", exe_bytes, 0o100644),
            ("7z.dll", dll_bytes, 0o100644),
        ]);
        let zip_path = tmp.join("7zip.zip");
        fs::write(&zip_path, &zip_bytes).unwrap();

        let mut files = BTreeMap::new();
        files.insert("7z.exe".into(), sha256_bytes(exe_bytes));
        files.insert("7z.dll".into(), sha256_bytes(dll_bytes));

        let plan = ComponentStagingPlan {
            url: None,
            sha256: sha256_bytes(&zip_bytes),
            files: files.clone(),
            minimum_version: "26.06".into(),
        };

        let managed_root = tmp.join("components");
        // Rejects without explicit user approval
        assert_eq!(
            stage_component_archive(
                "7zip",
                &zip_path,
                &plan,
                false,
                &managed_root,
                Some(|_: &str, _: &Path, _: &str| Ok("26.06".into())),
            ),
            Err(ComponentInstallError::ApprovalRequired)
        );

        // Stages cleanly with approval + valid hashes
        let res = stage_component_archive(
            "7zip",
            &zip_path,
            &plan,
            true,
            &managed_root,
            Some(|_: &str, _: &Path, _: &str| Ok("26.06".into())),
        )
        .expect("stage valid component");
        assert_eq!(res.status, "installed");
        assert!(managed_root.join("7zip").join(MANAGED_MARKER).is_file());
        assert!(is_managed_destination(&managed_root.join("7zip"), "7zip"));

        // Tamper with a file inside the managed folder -> refuses overwrite!
        fs::write(managed_root.join("7zip").join("7z.dll"), b"tampered").unwrap();
        assert!(!is_managed_destination(&managed_root.join("7zip"), "7zip"));
        assert_eq!(
            stage_component_archive(
                "7zip",
                &zip_path,
                &plan,
                true,
                &managed_root,
                Some(|_: &str, _: &Path, _: &str| Ok("26.06".into())),
            ),
            Err(ComponentInstallError::UnmanagedDestination)
        );

        // Symlink entry inside ZIP is rejected
        let symlink_zip = build_stored_zip(&[
            ("7z.exe", exe_bytes, 0o120777),
            ("7z.dll", dll_bytes, 0o100644),
        ]);
        let sym_zip_path = tmp.join("sym.zip");
        fs::write(&sym_zip_path, &symlink_zip).unwrap();
        let sym_plan = ComponentStagingPlan {
            url: None,
            sha256: sha256_bytes(&symlink_zip),
            files,
            minimum_version: "26.06".into(),
        };
        let clean_root = tmp.join("components_clean");
        assert!(matches!(
            stage_component_archive(
                "7zip",
                &sym_zip_path,
                &sym_plan,
                true,
                &clean_root,
                Some(|_: &str, _: &Path, _: &str| Ok("26.06".into())),
            ),
            Err(ComponentInstallError::InvalidArchive(_))
        ));

        let _ = fs::remove_dir_all(&tmp);
    }
}
