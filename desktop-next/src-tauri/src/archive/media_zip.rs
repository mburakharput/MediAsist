use crate::file_safety::{archive_member_path, open_existing_file, open_parent};
use flate2::read::DeflateDecoder;
use std::{
    collections::{HashMap, HashSet},
    fs::{self, File, OpenOptions},
    io::{Read, Seek, SeekFrom, Write},
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, AtomicU64, Ordering},
};

const MAX_DIRECTORY: u64 = 32 * 1024 * 1024;
const MAX_UNPACKED: u64 = 64 * 1024 * 1024 * 1024;
const MAX_FILES: usize = 10_000;
const INVALID: &str = "ZIP yapısı geçersiz veya desteklenmiyor.";

struct Member {
    path: PathBuf,
    raw_name: Vec<u8>,
    directory: bool,
    method: u16,
    flags: u16,
    crc: u32,
    compressed: u64,
    size: u64,
    offset: u64,
}

fn u16_at(bytes: &[u8], index: usize) -> u16 {
    u16::from_le_bytes(bytes[index..index + 2].try_into().expect("checked ZIP header"))
}

fn u32_at(bytes: &[u8], index: usize) -> u32 {
    u32::from_le_bytes(bytes[index..index + 4].try_into().expect("checked ZIP header"))
}

fn u64_at(bytes: &[u8], index: usize) -> u64 {
    u64::from_le_bytes(bytes[index..index + 8].try_into().expect("checked ZIP64 header"))
}

fn member_name(name: &[u8], flags: u16) -> Result<String, String> {
    if flags & (1 << 11) != 0 {
        return String::from_utf8(name.to_vec()).map_err(|_| "Geçersiz UTF-8 ZIP dosya adı.".into());
    }
    const CP437: [char; 128] = [
        'Ç', 'ü', 'é', 'â', 'ä', 'à', 'å', 'ç', 'ê', 'ë', 'è', 'ï', 'î', 'ì', 'Ä', 'Å',
        'É', 'æ', 'Æ', 'ô', 'ö', 'ò', 'û', 'ù', 'ÿ', 'Ö', 'Ü', '¢', '£', '¥', '₧', 'ƒ',
        'á', 'í', 'ó', 'ú', 'ñ', 'Ñ', 'ª', 'º', '¿', '⌐', '¬', '½', '¼', '¡', '«', '»',
        '░', '▒', '▓', '│', '┤', '╡', '╢', '╖', '╕', '╣', '║', '╗', '╝', '╜', '╛', '┐',
        '└', '┴', '┬', '├', '─', '┼', '╞', '╟', '╚', '╔', '╩', '╦', '╠', '═', '╬', '╧',
        '╨', '╤', '╥', '╙', '╘', '╒', '╓', '╫', '╪', '┘', '┌', '█', '▄', '▌', '▐', '▀',
        'α', 'ß', 'Γ', 'π', 'Σ', 'σ', 'µ', 'τ', 'Φ', 'Θ', 'Ω', 'δ', '∞', 'φ', 'ε', '∩',
        '≡', '±', '≥', '≤', '⌠', '⌡', '÷', '≈', '°', '∙', '·', '√', 'ⁿ', '²', '■', '\u{a0}',
    ];
    Ok(name.iter().map(|&byte| {
        if byte.is_ascii() { char::from(byte) } else { CP437[usize::from(byte - 128)] }
    }).collect())
}

fn zip64_directory(file: &mut File, locator_at: u64) -> Result<(u64, u64, u64, u64), String> {
    let mut locator = [0; 20];
    read_at(file, locator_at, &mut locator)?;
    if &locator[..4] != b"PK\x06\x07" || u32_at(&locator, 4) != 0 || u32_at(&locator, 16) != 1 {
        return Err(INVALID.into());
    }
    let offset = u64_at(&locator, 8);
    if offset.checked_add(56).is_none_or(|end| end > locator_at) { return Err(INVALID.into()); }
    let mut header = [0; 56];
    read_at(file, offset, &mut header)?;
    if &header[..4] != b"PK\x06\x06" || u64_at(&header, 4) != locator_at - offset - 12
        || u32_at(&header, 16) != 0 || u32_at(&header, 20) != 0
        || u64_at(&header, 24) != u64_at(&header, 32)
    {
        return Err(INVALID.into());
    }
    Ok((u64_at(&header, 32), u64_at(&header, 40), u64_at(&header, 48), offset))
}

fn member_sizes(header: &[u8], mut extra: &[u8]) -> Result<(u64, u64, u64), String> {
    let mut fields = [u32_at(header, 24), u32_at(header, 20), u32_at(header, 42)].map(u64::from);
    let disk = u16_at(header, 34);
    if !matches!(disk, 0 | u16::MAX) { return Err(INVALID.into()); }
    if disk == 0 && !fields.contains(&u64::from(u32::MAX)) {
        return Ok((fields[0], fields[1], fields[2]));
    }
    while extra.len() >= 4 {
        let length = usize::from(u16_at(extra, 2));
        let data = extra.get(4..4 + length).ok_or(INVALID)?;
        if u16_at(extra, 0) == 1 {
            let mut position = 0;
            for field in &mut fields {
                if *field == u64::from(u32::MAX) {
                    *field = u64_at(data.get(position..position + 8).ok_or(INVALID)?, 0);
                    position += 8;
                }
            }
            if disk == u16::MAX && u32_at(data.get(position..position + 4).ok_or(INVALID)?, 0) != 0 {
                return Err(INVALID.into());
            }
            return Ok((fields[0], fields[1], fields[2]));
        }
        extra = &extra[4 + length..];
    }
    Err(INVALID.into())
}

fn read_at(file: &mut File, offset: u64, bytes: &mut [u8]) -> Result<(), String> {
    file.seek(SeekFrom::Start(offset)).and_then(|_| file.read_exact(bytes))
        .map_err(|_| INVALID.to_owned())
}

fn directory(file: &mut File) -> Result<(u64, Vec<Member>), String> {
    let size = file.metadata().map_err(|e| e.to_string())?.len();
    let tail_size = size.min(65557);
    if tail_size < 22 { return Err(INVALID.into()); }
    let mut tail = vec![0; tail_size as usize];
    read_at(file, size - tail_size, &mut tail)?;
    let end = (0..=tail.len() - 22).rev().find(|&at| {
        &tail[at..at + 4] == b"PK\x05\x06" && at + 22 + usize::from(u16_at(&tail, at + 20)) == tail.len()
    }).ok_or(INVALID)?;
    let end_at = size - tail_size + end as u64;
    let count = u16_at(&tail, end + 10);
    let length = u32_at(&tail, end + 12);
    let start = u32_at(&tail, end + 16);
    let disk = u16_at(&tail, end + 4);
    let directory_disk = u16_at(&tail, end + 6);
    if !matches!(disk, 0 | u16::MAX) || !matches!(directory_disk, 0 | u16::MAX)
        || !matches!(u16_at(&tail, end + 8), u16::MAX) && u16_at(&tail, end + 8) != count {
        return Err(INVALID.into());
    }
    let (count, length, start, directory_end) =
        if disk == u16::MAX || directory_disk == u16::MAX || count == u16::MAX
            || u16_at(&tail, end + 8) == u16::MAX || length == u32::MAX || start == u32::MAX
            || u64::from(start) + u64::from(length) != end_at {
            zip64_directory(file, end_at.checked_sub(20).ok_or(INVALID)?)?
        } else {
            (u64::from(count), u64::from(length), u64::from(start), end_at)
        };
    if count > MAX_FILES as u64
        || length > MAX_DIRECTORY || start.checked_add(length) != Some(directory_end) {
        return Err(INVALID.into());
    }
    let mut bytes = vec![0; length as usize];
    read_at(file, start, &mut bytes)?;
    let mut cursor = 0;
    let mut members = Vec::with_capacity(count as usize);
    let mut paths = HashMap::new();
    let mut declared = HashSet::new();
    let mut total = 0u64;
    for _ in 0..count {
        let header = bytes.get(cursor..cursor + 46).ok_or(INVALID)?;
        if &header[..4] != b"PK\x01\x02" { return Err(INVALID.into()); }
        let flags = u16_at(header, 8);
        let method = u16_at(header, 10);
        let name_len = usize::from(u16_at(header, 28));
        if name_len > 1024 { return Err(INVALID.into()); }
        let name = bytes.get(cursor + 46..cursor + 46 + name_len).ok_or(INVALID)?;
        let extra_start = cursor + 46 + name_len;
        let extra_end = extra_start + usize::from(u16_at(header, 30));
        let extra = bytes.get(extra_start..extra_end).ok_or(INVALID)?;
        cursor = extra_end + usize::from(u16_at(header, 32));
        let text = member_name(name, flags)?;
        let attributes = u32_at(header, 38);
        let unix_type = (attributes >> 16) & 0o170000;
        let is_dir = text.ends_with(['/', '\\']) || unix_type == 0o040000 || attributes & 0x10 != 0;
        let special = !matches!(unix_type, 0 | 0o040000 | 0o100000) || attributes & 0x400 != 0;
        let path = archive_member_path(&text, is_dir, special, flags & 0x41 != 0)
            .map_err(|_| "ZIP güvenli olmayan yol, bağlantı veya şifreli üye içeriyor.")?;
        if path.components().count() > 32 { return Err(INVALID.into()); }
        let (size, compressed, offset) = member_sizes(header, extra)?;
        if !matches!(method, 0 | 8)
            || offset >= start || (is_dir && size != 0) || size > compressed.saturating_mul(1000).max(1024 * 1024) {
            return Err(INVALID.into());
        }
        total = total.checked_add(size).ok_or(INVALID)?;
        if total > MAX_UNPACKED { return Err("ZIP açılmış boyut sınırını aşıyor.".into()); }
        if path.extension().and_then(|ext| ext.to_str()).is_some_and(|ext| {
            ["zip", "rar", "7z"].iter().any(|archive| ext.eq_ignore_ascii_case(archive))
        }) {
            return Err("İç içe arşivler desteklenmiyor.".into());
        }
        let key = path.to_string_lossy().replace('\\', "/").to_uppercase();
        if !declared.insert(key) { return Err("ZIP içinde aynı hedef adı iki kez kullanılıyor.".into()); }
        for ancestor in path.ancestors().filter(|part| !part.as_os_str().is_empty()) {
            let key = ancestor.to_string_lossy().replace('\\', "/").to_uppercase();
            let directory = ancestor != path || is_dir;
            if paths.insert(key, directory).is_some_and(|previous| previous != directory) {
                return Err("ZIP içinde dosya ve klasör adları çakışıyor.".into());
            }
        }
        members.push(Member { path, raw_name: name.to_vec(), directory: is_dir, method, flags,
            crc: u32_at(header, 16), compressed, size, offset });
    }
    if cursor != bytes.len() { return Err(INVALID.into()); }
    Ok((start, members))
}

fn extract_member(
    file: &mut File,
    member: &Member,
    central: u64,
    target: &Path,
    cancel: &AtomicBool,
) -> Result<(), String> {
    if cancel.load(Ordering::Acquire) {
        return Err("ZIP içe aktarma iptal edildi.".into());
    }
    let mut header = [0; 30];
    read_at(file, member.offset, &mut header)?;
    let name_size = usize::from(u16_at(&header, 26));
    let header_size = 30 + name_size as u64 + u64::from(u16_at(&header, 28));
    let data_offset = member.offset.checked_add(header_size).ok_or(INVALID)?;
    if &header[..4] != b"PK\x03\x04" || u16_at(&header, 6) != member.flags
        || u16_at(&header, 8) != member.method || name_size != member.raw_name.len()
        || data_offset.checked_add(member.compressed).is_none_or(|end| end > central) {
        return Err(INVALID.into());
    }
    let mut name = vec![0; name_size];
    read_at(file, member.offset + 30, &mut name)?;
    if name != member.raw_name { return Err(INVALID.into()); }
    file.seek(SeekFrom::Start(data_offset)).map_err(|_| INVALID)?;
    let compressed = file.take(member.compressed);
    let mut reader: Box<dyn Read + '_> = if member.method == 8 {
        Box::new(DeflateDecoder::new(compressed))
    } else {
        Box::new(compressed)
    };
    let mut writer = OpenOptions::new().write(true).create_new(true).open(target)
        .map_err(|error| error.to_string())?;
    let mut buffer = [0u8; 64 * 1024];
    let mut decoded = 0u64;
    let mut crc = crc32fast::Hasher::new();
    loop {
        if cancel.load(Ordering::Acquire) {
            return Err("ZIP içe aktarma iptal edildi.".into());
        }
        let count = reader.read(&mut buffer).map_err(|_| INVALID)?;
        if count == 0 { break; }
        decoded += count as u64;
        if decoded > member.size { return Err(INVALID.into()); }
        crc.update(&buffer[..count]);
        writer.write_all(&buffer[..count]).map_err(|error| error.to_string())?;
    }
    if decoded != member.size || crc.finalize() != member.crc {
        return Err("ZIP dosya boyutu veya CRC doğrulaması başarısız.".into());
    }
    writer.sync_all().map_err(|error| error.to_string())
}

#[derive(serde::Serialize)]
pub struct ImportedZip {
    pub folder: PathBuf,
    pub files: usize,
}

/// Extracts into a newly created, application-owned directory under a
/// caller-verified destination. No path inside the ZIP names a destination root.
pub fn import_zip(source_root: &Path, name: &str, destination: &Path) -> Result<ImportedZip, String> {
    import_zip_cancellable(source_root, name, destination, &AtomicBool::new(false))
}

pub fn import_zip_cancellable(
    source_root: &Path,
    name: &str,
    destination: &Path,
    cancel: &AtomicBool,
) -> Result<ImportedZip, String> {
    static NEXT: AtomicU64 = AtomicU64::new(0);
    if cancel.load(Ordering::Acquire) {
        return Err("ZIP içe aktarma iptal edildi.".into());
    }
    let mut source = open_existing_file(source_root, name).map_err(|_| "Kaynak ZIP açılamadı.")?;
    let file = source.reader();
    let (central, members) = directory(file)?;
    if cancel.load(Ordering::Acquire) {
        return Err("ZIP içe aktarma iptal edildi.".into());
    }
    let folder = loop {
        let id = NEXT.fetch_add(1, Ordering::Relaxed);
        let folder = destination.join(format!("ZIP-{}-{id}", std::process::id()));
        match fs::create_dir(&folder) {
            Ok(()) => break folder,
            Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(error.to_string()),
        }
    };
    let result = (|| {
        let mut files = 0;
        for member in members {
            if cancel.load(Ordering::Acquire) {
                return Err("ZIP içe aktarma iptal edildi.".into());
            }
            let relative = member.path.to_str().expect("validated UTF-8 ZIP path");
            if member.directory {
                open_parent(&folder, &format!("{relative}/.unused"), true)
                    .map_err(|_| "ZIP hedef klasörü oluşturulamadı.")?;
            } else {
                let (target, _parents) = open_parent(&folder, relative, true)
                    .map_err(|_| "ZIP hedef klasörü oluşturulamadı.")?;
                extract_member(file, &member, central, &target, cancel)?;
                files += 1;
            }
        }
        Ok(ImportedZip { folder: folder.clone(), files })
    })();
    if result.is_err() { let _ = fs::remove_dir_all(&folder); }
    result
}
