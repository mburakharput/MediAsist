//! Read-only RAR inspection using the approved 7-Zip adapter.
use crate::{
    file_safety::{ExistingPathError, OpenedFile, archive_member_path, open_existing_file, open_parent, windows_relative_path},
    media::{ToolProcessError, process},
};
use regex::Regex;
use std::{
    collections::{BTreeMap, HashSet},
    fs::{self, OpenOptions},
    io::{self, Read, Write},
    path::{Path, PathBuf},
    process::Command,
    sync::{LazyLock, atomic::{AtomicBool, AtomicU64, Ordering}},
    time::Duration,
};

static PART: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(?i)^(.+\.part)([0-9]{1,4})(\.rar)$").unwrap());
static OLD_PART: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(?i)^(.+)\.r([0-9]{2})$").unwrap());

#[derive(Debug, PartialEq, Eq)]
enum Volumes {
    Modern { prefix: String, width: usize },
    Legacy { stem: String },
}

fn first_volume(selected: &str) -> Result<(String, Volumes), String> {
    if windows_relative_path(selected).is_err() || selected.contains(['/', '\\']) {
        return Err("Geçerli bir RAR dosyası seçin.".into());
    }
    if let Some(parts) = PART.captures(selected) {
        let width = parts[2].len();
        if parts[2].parse::<usize>().ok() == Some(0) { return Err("RAR parça numarası geçersiz.".into()); }
        let prefix = parts[1].to_owned();
        let first = format!("{prefix}{:0width$}{}", 1, &parts[3]);
        return Ok((first, Volumes::Modern { prefix, width }));
    }
    if let Some(parts) = OLD_PART.captures(selected) {
        let stem = parts[1].to_owned();
        return Ok((format!("{stem}.rar"), Volumes::Legacy { stem }));
    }
    let path = Path::new(selected);
    if !path
        .extension()
        .and_then(|ext| ext.to_str())
        .is_some_and(|ext| matches!(ext.to_ascii_lowercase().as_str(), "rar" | "zip" | "7z"))
    {
        return Err("Geçerli bir arşiv dosyası (.rar, .zip veya .7z) seçin.".into());
    }
    let stem = path.file_stem().and_then(|name| name.to_str()).ok_or("RAR adı okunamadı.")?.to_owned();
    Ok((selected.to_owned(), Volumes::Legacy { stem }))
}

pub fn is_rar_name(name: &str) -> bool {
    first_volume(name).is_ok()
}

pub(crate) fn archive_family_key(path: &Path) -> Option<PathBuf> {
    let (first, _) = first_volume(path.file_name()?.to_str()?).ok()?;
    Some(path.with_file_name(first.to_lowercase()))
}

/// If one or more dropped paths all belong to the same RAR archive family in the
/// same directory, returns the resolved first volume path.
pub fn resolve_dropped_rar_paths(paths: &[PathBuf]) -> Option<PathBuf> {
    let first_path = paths.first()?;
    let parent = first_path.parent().filter(|p| p.is_absolute())?;
    let first_name = first_path.file_name()?.to_str()?;
    let (canonical_first, _) = first_volume(first_name).ok()?;
    for item in &paths[1..] {
        if item.parent() != Some(parent) {
            return None;
        }
        let name = item.file_name()?.to_str()?;
        let (item_first, _) = first_volume(name).ok()?;
        if !item_first.eq_ignore_ascii_case(&canonical_first) {
            return None;
        }
    }
    Some(parent.join(first_name))
}

fn volume_number(family: &Volumes, filename: &str) -> Option<usize> {
    match family {
        Volumes::Modern { prefix, width } => {
            let parts = PART.captures(filename)?;
            let digits = &parts[2];
            let invalid_width = if *width == 1 { digits.starts_with('0') } else { digits.len() != *width };
            if parts[1].to_uppercase() != prefix.to_uppercase() || invalid_width {
                return None;
            }
            parts[2].parse().ok()
        }
        Volumes::Legacy { stem } => {
            let parts = OLD_PART.captures(filename)?;
            if parts[1].to_uppercase() != stem.to_uppercase() { return None; }
            Some(parts[2].parse::<usize>().ok()? + 2)
        }
    }
}

fn guarded_volumes(root: &Path, selected: &str) -> Result<(String, Vec<OpenedFile>), String> {
    let (mut first, mut family) = first_volume(selected)?;
    let mut first_handle = open_existing_file(root, &first);
    if matches!(&first_handle, Err(ExistingPathError::Io { source, .. }) if source.kind() == io::ErrorKind::NotFound)
        && let Volumes::Modern { prefix, width } = &mut family
        && *width > 1
        && PART.captures(selected).is_some_and(|parts| !parts[2].starts_with('0'))
    {
        first = format!("{prefix}1.rar");
        *width = 1;
        first_handle = open_existing_file(root, &first);
    }
    let first_handle = first_handle
        .map_err(|_| format!("İlk RAR parçası eksik veya kullanılamıyor: {first}"))?;
    let mut parts = BTreeMap::new();
    for entry in fs::read_dir(root).map_err(|_| "RAR klasörü okunamadı.")? {
        let entry = entry.map_err(|_| "RAR klasör girdisi okunamadı.")?;
        let Ok(name) = entry.file_name().into_string() else { continue; };
        let Some(number) = volume_number(&family, &name) else { continue; };
        if number <= 1 { continue; }
        if parts.len() >= 999 || parts.insert(number, name).is_some() {
            return Err("RAR parça adları çakışıyor veya parça sınırı aşıldı.".into());
        }
    }
    let mut handles = vec![first_handle];
    for (index, (number, name)) in parts.into_iter().enumerate() {
        if number != index + 2 { return Err(format!("RAR arşivinin {}. parçası eksik.", index + 2)); }
        handles.push(open_existing_file(root, &name)
            .map_err(|_| format!("RAR parçası açılamadı: {name}"))?);
    }
    Ok((first, handles))
}

#[derive(Debug, PartialEq, Eq)]
pub struct RarMember {
    pub path: PathBuf,
    pub size: u64,
    pub directory: bool,
    name: String,
    packed_size: Option<u64>,
    crc: Option<u32>,
}

#[derive(Debug, PartialEq, Eq)]
pub struct RarInventory {
    pub first_volume: String,
    pub volumes: usize,
    pub solid: bool,
    pub members: Vec<RarMember>,
}

fn record(text: &str) -> Result<BTreeMap<&str, &str>, String> {
    let mut fields = BTreeMap::new();
    let mut in_brace_block = false;
    let mut saw_comment_header = false;
    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        if in_brace_block {
            if trimmed == "}" {
                in_brace_block = false;
            }
            continue;
        }
        if saw_comment_header && trimmed == "{" {
            in_brace_block = true;
            saw_comment_header = false;
            continue;
        }
        saw_comment_header = false;
        let parsed = line
            .split_once(" = ")
            .or_else(|| line.strip_suffix(" =").map(|name| (name, "")));
        let Some((name, value)) = parsed else {
            // Ignore continuation lines (e.g., multi-line comments or 7-Zip warnings/notes).
            continue;
        };
        if name == "Comment" && value.is_empty() {
            saw_comment_header = true;
        }
        fields.entry(name).or_insert(value);
    }
    if fields.is_empty() {
        return Err("RAR üye listesi okunamadı.".into());
    }
    Ok(fields)
}

fn parse_listing(text: &str, first_volume: String, expected_volumes: usize) -> Result<RarInventory, String> {
    let text = text.replace("\r\n", "\n");
    let (_, contents) = text.split_once("\n--\n").ok_or("RAR üst bilgisi okunamadı.")?;
    let (metadata, members) = contents.split_once("\n----------\n").ok_or("RAR üye listesi okunamadı.")?;
    let metadata = record(metadata)?;
    if !matches!(metadata.get("Type").copied(), Some("Rar" | "Rar5"))
        || metadata.get("Encrypted") == Some(&"+")
    {
        return Err("Şifreli veya geçersiz RAR desteklenmiyor.".into());
    }
    let volumes = metadata.get("Volumes").and_then(|value| value.parse::<usize>().ok()).unwrap_or(1);
    if volumes != expected_volumes {
        return Err("RAR parçaları eksik veya arşivle uyuşmuyor.".into());
    }
    let mut seen = HashSet::new();
    let mut result = RarInventory { first_volume, volumes, solid: metadata.get("Solid") == Some(&"+"), members: Vec::new() };
    for entry in members.split("\n\n").filter(|entry| !entry.trim().is_empty()) {
        if result.members.len() >= 10_000 { return Err("RAR üye sınırı aşıldı.".into()); }
        let Ok(fields) = record(entry) else { continue; };
        if !fields.contains_key("Path") { continue; }
        if fields.get("Split After") == Some(&"+") {
            return Err("RAR arşivinin devam parçası eksik.".into());
        }
        let name = fields.get("Path").ok_or("RAR üye yolu okunamadı.")?;
        if name.len() > 1024 { return Err("RAR üye yolu çok uzun.".into()); }
        let directory = fields.get("Folder") == Some(&"+") || fields.get("Attributes")
            .is_some_and(|attributes| attributes.starts_with('D'));
        let link = ["Symbolic Link", "Hard Link", "Copy Link"].iter()
            .any(|key| fields.get(key).is_some_and(|value| !value.is_empty()))
            || fields.get("Alternate Stream") == Some(&"+");
        let path = archive_member_path(name, directory, link, fields.get("Encrypted") == Some(&"+"))
            .map_err(|_| "RAR güvenli olmayan yol, bağlantı veya şifreli üye içeriyor.")?;
        if !seen.insert(path.to_string_lossy().replace('\\', "/").to_uppercase()) {
            return Err("RAR içinde aynı hedef adı iki kez kullanılıyor.".into());
        }
        let size = fields.get("Size").and_then(|value| value.parse().ok()).ok_or("RAR üye boyutu okunamadı.")?;
        let packed_size = fields.get("Packed Size").filter(|size| !size.is_empty())
            .map(|size| size.parse::<u64>()).transpose().map_err(|_| "RAR sıkıştırılmış boyutu okunamadı.")?;
        let crc = fields.get("CRC").filter(|value| !value.is_empty())
            .map(|value| u32::from_str_radix(value, 16)).transpose().map_err(|_| "RAR CRC bilgisi okunamadı.")?;
        result.members.push(RarMember { path, size, directory, name: (*name).to_owned(), packed_size, crc });
    }
    Ok(result)
}

/// Lists a RAR without extracting any entries. Tool discovery and trust are
/// the caller's responsibility. All source volumes are pinned during listing.
pub fn inspect_rar(tool_dir: &Path, root: &Path, selected: &str, cancel: &AtomicBool) -> Result<RarInventory, String> {
    let (first, mut volumes) = guarded_volumes(root, selected)?;
    let archive_type = rar_type(&mut volumes[0])?;
    let _tools = guard_tools(tool_dir)?;
    read_inventory(tool_dir, &root.join(&first), first, archive_type, volumes.len(), cancel)
}

fn rar_type(first: &mut OpenedFile) -> Result<&'static str, String> {
    let mut signature = [0; 8];
    first.reader().read_exact(&mut signature).map_err(|_| "RAR başlığı okunamadı.")?;
    if &signature == b"Rar!\x1a\x07\x01\x00" {
        Ok("-trar5")
    } else if &signature[..7] == b"Rar!\x1a\x07\x00" {
        Ok("-trar")
    } else {
        Err("RAR başlığı geçersiz.".into())
    }
}

fn guard_tools(tool_dir: &Path) -> Result<[OpenedFile; 2], String> {
    let exe = open_existing_file(tool_dir, "7z.exe").map_err(|_| "7-Zip bulunamadı.")?;
    let library = open_existing_file(tool_dir, "7z.dll").map_err(|_| "7-Zip kitaplığı bulunamadı.")?;
    Ok([exe, library])
}

fn seven_zip(tool_dir: &Path) -> Command {
    let mut command = Command::new(tool_dir.join("7z.exe"));
    command.current_dir(tool_dir).env_clear();
    if let Some(system_root) = std::env::var_os("SystemRoot") { command.env("SystemRoot", system_root); }
    command
}

fn read_inventory(tool_dir: &Path, archive: &Path, first: String, archive_type: &str,
    volume_count: usize, cancel: &AtomicBool,
) -> Result<RarInventory, String> {
    let mut command = seven_zip(tool_dir);
    command.args(["l", archive_type, "-slt", "-sccUTF-8", "-bsp0", "--"]).arg(archive);
    let output = process::run(command, Duration::from_secs(120), 8 * 1024 * 1024, cancel)
        .map_err(|_| "RAR açılamadı; arşiv veya parçaları eksik, şifreli ya da bozuk olabilir.")?;
    let listing = std::str::from_utf8(&output.stdout).map_err(|_| "RAR listesi UTF-8 olarak okunamadı.")?;
    parse_listing(listing, first, volume_count)
}

pub struct ImportedRar {
    pub folder: PathBuf,
    pub files: usize,
}

fn is_media(member: &RarMember) -> bool {
    !member.directory && member.path.extension().and_then(|ext| ext.to_str()).is_some_and(|ext| {
        matches!(ext.to_ascii_lowercase().as_str(),
            "mkv" | "mp4" | "avi" | "m4v" | "ts" | "wmv" | "mov" | "webm" |
            "srt" | "ass" | "ssa" | "vtt" | "sub" | "idx")
    })
}

/// Reads one member at a time through stdout. 7-Zip never receives an output path.
pub fn import_rar(tool_dir: &Path, root: &Path, selected: &str, destination: &Path,
    cancel: &AtomicBool,
) -> Result<ImportedRar, String> {
    static NEXT: AtomicU64 = AtomicU64::new(0);
    let (first, mut volumes) = guarded_volumes(root, selected)?;
    let kind = rar_type(&mut volumes[0])?;
    let _tools = guard_tools(tool_dir)?;
    let archive = root.join(&first);
    let inventory = read_inventory(tool_dir, &archive, first, kind, volumes.len(), cancel)?;
    let members: Vec<_> = inventory.members.into_iter().filter(is_media).collect();
    if members.is_empty() { return Err("RAR içinde desteklenen medya veya altyazı yok.".into()); }
    let mut total = 0u64;
    for member in &members {
        total = total.checked_add(member.size).ok_or("RAR boyut sınırı aşıldı.")?;
        if total > 200 * 1024 * 1024 * 1024 || member.size > 64 * 1024 * 1024
            && member.packed_size.is_some_and(|packed| member.size > packed.max(1).saturating_mul(500))
        {
            return Err("RAR açılmış boyut veya sıkıştırma oranı sınırını aşıyor.".into());
        }
    }
    let folder = loop {
        let id = NEXT.fetch_add(1, Ordering::Relaxed);
        let folder = destination.join(format!("RAR-{}-{id}", std::process::id()));
        match fs::create_dir(&folder) {
            Ok(()) => break folder,
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(error.to_string()),
        }
    };
    let outcome = (|| {
        for member in &members {
            if cancel.load(Ordering::Relaxed) { return Err("RAR içe aktarma iptal edildi.".into()); }
            let relative = member.path.to_str().ok_or("RAR çıkış yolu okunamadı.")?;
            let (target, _parents) = open_parent(&folder, relative, true)
                .map_err(|_| "RAR hedef klasörü güvenli biçimde oluşturulamadı.")?;
            let writer = OpenOptions::new().write(true).create_new(true).open(target).map_err(|error| error.to_string())?;
            let mut command = seven_zip(tool_dir);
            command.args(["x", kind, "-so", "-spd", "-sccUTF-8", "-bsp0"])
                .arg(format!("-i!{}", member.name)).arg("--").arg(&archive);
            let size = member.size;
            let crc = member.crc;
            process::run_with_stdout(command, Duration::from_secs(7200), 64 * 1024, cancel,
                move |reader, exceeded| copy_member(reader, writer, size, crc, exceeded))
                .map_err(|error| format!("RAR üyesi doğrulanamadı: {} ({error:?})", member.name))?;
        }
        Ok(ImportedRar { folder: folder.clone(), files: members.len() })
    })();
    if outcome.is_err() { let _ = fs::remove_dir_all(&folder); }
    outcome
}

fn copy_member(mut reader: impl Read, mut writer: std::fs::File, expected: u64, crc: Option<u32>,
    exceeded: &AtomicBool,
) -> Result<(), ToolProcessError> {
    let mut hash = crc32fast::Hasher::new();
    let mut bytes = 0u64;
    let mut buffer = [0; 64 * 1024];
    loop {
        let count = reader.read(&mut buffer).map_err(ToolProcessError::Io)?;
        if count == 0 { break; }
        bytes += count as u64;
        if bytes > expected {
            exceeded.store(true, Ordering::Release);
            return Err(ToolProcessError::OutputLimit);
        }
        hash.update(&buffer[..count]);
        writer.write_all(&buffer[..count]).map_err(ToolProcessError::Io)?;
    }
    if bytes != expected || crc.is_some_and(|value| hash.finalize() != value) {
        return Err(ToolProcessError::Io(io::Error::other("RAR üye boyutu veya CRC uyuşmuyor.")));
    }
    writer.sync_all().map_err(ToolProcessError::Io)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resolves_numbered_and_legacy_first_names() {
        assert_eq!(first_volume("Dizi.part03.rar").unwrap().0, "Dizi.part01.rar");
        assert_eq!(first_volume("Dizi.r03").unwrap().0, "Dizi.rar");
        assert!(first_volume("Dizi.part0.rar").is_err());
        assert!(first_volume("../Dizi.rar").is_err());
        let (_, family) = first_volume("Dizi.part1.rar").unwrap();
        assert_eq!(volume_number(&family, "DIZI.PART10.RAR"), Some(10));
        assert_eq!(volume_number(&family, "Dizi.part010.rar"), None);
    }

    #[test]
    fn rejects_traversal_links_and_incomplete_entries_in_listing() {
        let head = "\n--\nType = Rar5\nVolumes = 1\n\n----------\n";
        for sample in [
            "Path = ../outside.srt\nSize = 4",
            "Path = in.srt\nSize = 4\nSymbolic Link = out.srt",
            "Path = in.srt\nSize = 4\nSplit After = +",
            "Path = in.srt\nSize = 4\nEncrypted = +",
        ] {
            assert!(parse_listing(&format!("{head}{sample}"), "test.rar".into(), 1).is_err());
        }
    }

    #[test]
    fn real_seven_zip_multipart_rar_drop_extracts_rejects_missing_parts_and_preserves_sources() {
        let seven_zip_dir = Path::new(r"C:\Program Files\7-Zip");
        if !seven_zip_dir.join("7z.exe").is_file() {
            return;
        }
        let fixtures = Path::new(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .and_then(Path::parent)
            .expect("workspace root")
            .join("tests")
            .join("fixtures")
            .join("rar");
        if !fixtures.join("multipart.part1.rar").is_file() {
            return;
        }

        let tmp = std::env::temp_dir().join(format!(
            "mediasist_rar_drop_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let src_dir = tmp.join("source");
        let out_dir = tmp.join("extracted");
        fs::create_dir_all(&src_dir).unwrap();
        fs::create_dir_all(&out_dir).unwrap();

        let mut original_hashes = Vec::new();
        let mut all_part_paths = Vec::new();
        for idx in 1..=5 {
            let name = format!("multipart.part{idx}.rar");
            let data = fs::read(fixtures.join(&name)).unwrap();
            original_hashes.push((name.clone(), crate::media::remux::sha256_bytes(&data)));
            let dst = src_dir.join(&name);
            fs::write(&dst, &data).unwrap();
            all_part_paths.push(dst);
        }

        // 1. Explorer multi-select drop of all 5 RAR volumes resolves to same family
        let resolved = resolve_dropped_rar_paths(&all_part_paths).expect("same RAR family");
        assert_eq!(resolved, src_dir.join("multipart.part1.rar"));

        // 2. Dropping middle volume (`multipart.part3.rar`) extracts cleanly and preserves all 5 hashes
        let cancel = AtomicBool::new(false);
        let imported = import_rar(seven_zip_dir, &src_dir, "multipart.part3.rar", &out_dir, &cancel)
            .expect("extract 5-part RAR via middle volume");
        assert!(imported.files >= 1);
        for (name, expected_sha) in &original_hashes {
            let current = fs::read(src_dir.join(name)).unwrap();
            assert_eq!(&crate::media::remux::sha256_bytes(&current), expected_sha);
        }

        // 3. Missing middle volume (`multipart.part2.rar`) fails cleanly, leaves no partial output, preserves remaining sources
        let miss_mid_dir = tmp.join("missing_mid");
        fs::create_dir_all(&miss_mid_dir).unwrap();
        for (name, _) in &original_hashes {
            if name != "multipart.part2.rar" {
                fs::copy(src_dir.join(name), miss_mid_dir.join(name)).unwrap();
            }
        }
        let miss_out = tmp.join("miss_out");
        fs::create_dir_all(&miss_out).unwrap();
        let err_mid = import_rar(seven_zip_dir, &miss_mid_dir, "multipart.part1.rar", &miss_out, &cancel)
            .err()
            .expect("missing part 2 must fail");
        assert!(err_mid.contains("eksik"));
        assert_eq!(fs::read_dir(&miss_out).unwrap().count(), 0);
        for (name, expected_sha) in &original_hashes {
            if name != "multipart.part2.rar" {
                let current = fs::read(miss_mid_dir.join(name)).unwrap();
                assert_eq!(&crate::media::remux::sha256_bytes(&current), expected_sha);
            }
        }

        // 4. Missing final volume (`multipart.part5.rar`) fails cleanly ("devam parçası eksik" / "parçaları eksik")
        let miss_last_dir = tmp.join("missing_last");
        fs::create_dir_all(&miss_last_dir).unwrap();
        for (name, _) in &original_hashes {
            if name != "multipart.part5.rar" {
                fs::copy(src_dir.join(name), miss_last_dir.join(name)).unwrap();
            }
        }
        assert!(import_rar(seven_zip_dir, &miss_last_dir, "multipart.part1.rar", &miss_out, &cancel).is_err());
        assert_eq!(fs::read_dir(&miss_out).unwrap().count(), 0);

        let _ = fs::remove_dir_all(&tmp);
    }
}
