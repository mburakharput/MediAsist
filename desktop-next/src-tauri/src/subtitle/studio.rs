/// Indexed playback timeline, Studio undo/redo history, conservative overlap
/// proposals, dual-editor atomic saving, and Faz 6 proposal/endpoint guards.
///
/// Mirrors: `AltyaziZamanIndeksi.py`, `AltyaziCakisma.py`, `DualStudio.py`,
///          `Faz6AltyaziOnerileri.py`.
use super::{
    encoding::{decode, encode_with_encoding},
    model::{Cue, exclusive_write_fsync, save_srt_in_place, validate_cues},
};
use regex::Regex;
use std::{
    collections::HashSet,
    fs,
    path::{Path, PathBuf},
};

/// Indexed active-cue lookup (`O(log N + K)`). Mirrors `AltyaziZamanIndeksi.py::CueTimeline`.
#[derive(Clone, Debug, Default)]
pub struct CueTimeline {
    starts: Vec<i64>,
    ends: Vec<i64>,
    indices: Vec<usize>,
    cues: Vec<Cue>,
    prefix_end: Vec<i64>,
}

impl CueTimeline {
    pub fn new(cues: &[Cue]) -> Self {
        let mut timeline = Self::default();
        timeline.rebuild(cues);
        timeline
    }

    pub fn rebuild(&mut self, cues: &[Cue]) {
        let mut ordered: Vec<(i64, i64, usize, Cue)> = cues
            .iter()
            .enumerate()
            .map(|(idx, cue)| (cue.start, cue.end, idx, cue.clone()))
            .collect();
        ordered.sort_by_key(|a| (a.0, a.2));

        self.starts.clear();
        self.ends.clear();
        self.indices.clear();
        self.cues.clear();
        self.prefix_end.clear();

        let mut maximum: i64 = -1;
        for (start, end, index, cue) in ordered {
            self.starts.push(start);
            self.ends.push(end);
            self.indices.push(index);
            self.cues.push(cue);
            if end > maximum {
                maximum = end;
            }
            self.prefix_end.push(maximum);
        }
    }

    pub fn active(&self, position_ms: i64) -> Vec<(usize, Cue)> {
        let stop = self.starts.partition_point(|&s| s <= position_ms);
        let first = self.prefix_end[..stop].partition_point(|&pe| pe <= position_ms);
        let mut matches: Vec<(usize, Cue)> = (first..stop)
            .filter(|&i| self.ends[i] > position_ms)
            .map(|i| (self.indices[i], self.cues[i].clone()))
            .collect();
        matches.sort_by_key(|item| item.0);
        matches
    }
}

/// Non-destructive editor draft & selection history stack.
#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct EditorSnapshot {
    pub cues: Vec<Cue>,
    pub active_row: Option<usize>,
    pub selected_rows: Vec<usize>,
}

#[derive(Clone, Debug)]
pub struct StudioHistory {
    undo_stack: Vec<EditorSnapshot>,
    redo_stack: Vec<EditorSnapshot>,
    max_entries: usize,
}

impl StudioHistory {
    pub fn new(max_entries: usize) -> Self {
        Self {
            undo_stack: Vec::new(),
            redo_stack: Vec::new(),
            max_entries: max_entries.max(1),
        }
    }

    pub fn push_snapshot(&mut self, current: EditorSnapshot) {
        if self.undo_stack.last() == Some(&current) {
            return;
        }
        if self.undo_stack.len() >= self.max_entries {
            self.undo_stack.remove(0);
        }
        self.undo_stack.push(current);
        self.redo_stack.clear();
    }

    pub fn undo(&mut self, current: EditorSnapshot) -> Option<EditorSnapshot> {
        let prev = self.undo_stack.pop()?;
        self.redo_stack.push(current);
        Some(prev)
    }

    pub fn redo(&mut self, current: EditorSnapshot) -> Option<EditorSnapshot> {
        let next = self.redo_stack.pop()?;
        self.undo_stack.push(current);
        Some(next)
    }

    pub fn can_undo(&self) -> bool {
        !self.undo_stack.is_empty()
    }

    pub fn can_redo(&self) -> bool {
        !self.redo_stack.is_empty()
    }
}

fn html_unescape_len(s: &str) -> usize {
    let entity_re =
        Regex::new(r"&(?:#(\d+)|#x([0-9a-fA-F]+)|([a-zA-Z]+));").expect("valid static regex");
    let mut count = 0usize;
    let mut last = 0usize;
    for caps in entity_re.captures_iter(s) {
        let m = caps.get(0).unwrap();
        count += s[last..m.start()].chars().count();
        let recognized = if let Some(dec) = caps.get(1) {
            dec.as_str()
                .parse::<u32>()
                .ok()
                .and_then(char::from_u32)
                .is_some()
        } else if let Some(hex) = caps.get(2) {
            u32::from_str_radix(hex.as_str(), 16)
                .ok()
                .and_then(char::from_u32)
                .is_some()
        } else if let Some(named) = caps.get(3) {
            matches!(
                named.as_str(),
                "amp" | "lt" | "gt" | "quot" | "apos" | "nbsp"
            )
        } else {
            false
        };
        if recognized {
            count += 1;
        } else {
            count += m.as_str().chars().count();
        }
        last = m.end();
    }
    count += s[last..].chars().count();
    count
}

/// Minimum safe reading duration in milliseconds (`max(500, ceil(chars / 25 * 1000))`).
/// Mirrors `AltyaziCakisma.py::reading_time()`.
pub fn reading_time(cue: &Cue) -> i64 {
    let strip_re = Regex::new(r"<[^>]*>|\{[^}]*\}").expect("valid static regex");
    let stripped = strip_re.replace_all(&cue.text, "");
    let char_len = html_unescape_len(&stripped);
    // Exact integer ceiling of (char_len * 1000) / 25 == char_len * 40
    let ms = (char_len as i64) * 40;
    ms.max(500)
}

pub type OverlapFixOutcome = (Vec<Cue>, Vec<(usize, usize)>);

/// Conservative overlap shrinkage proposal. Mirrors `AltyaziCakisma.py::suggest()`.
pub fn suggest_overlap_fixes(
    cues: &[Cue],
    gap_ms: i64,
    max_adjust_ms: i64,
) -> Result<OverlapFixOutcome, String> {
    validate_cues(cues)?;
    let mut after = cues.to_vec();
    let mut order: Vec<usize> = (0..after.len()).collect();
    order.sort_by_key(|&i| (after[i].start, i));

    let mut active: Vec<usize> = Vec::new();
    for &i in &order {
        let cur_start = after[i].start;
        active.retain(|&j| after[j].end > cur_start);
        if active.len() == 1 {
            let prev_idx = active[0];
            let prev_start = after[prev_idx].start;
            let prev_end = after[prev_idx].end;
            let cur_end = after[i].end;
            let adjustment = prev_end - cur_start + gap_ms;
            if prev_start < cur_start && prev_end < cur_end && adjustment <= max_adjust_ms {
                let candidate_prev_end = cur_start - gap_ms;
                if candidate_prev_end - prev_start >= reading_time(&after[prev_idx]) {
                    after[prev_idx].end = candidate_prev_end;
                } else {
                    let candidate_cur_start = prev_end + gap_ms;
                    if cur_end - candidate_cur_start >= reading_time(&after[i]) {
                        after[i].start = candidate_cur_start;
                    }
                }
            }
        }
        active.push(i);
    }
    validate_cues(&after)?;

    let mut post_order: Vec<usize> = (0..after.len()).collect();
    post_order.sort_by_key(|&i| (after[i].start, i));
    let mut remaining: Vec<(usize, usize)> = Vec::new();
    let mut post_active: Vec<usize> = Vec::new();
    for &i in &post_order {
        post_active.retain(|&j| after[j].end > after[i].start);
        for &j in &post_active {
            remaining.push((j, i));
        }
        post_active.push(i);
    }

    Ok((after, remaining))
}

#[derive(Clone, Debug)]
pub struct DualEditorSaveColumn {
    pub path: PathBuf,
    pub saved_raw: Vec<u8>,
    pub cues: Vec<Cue>,
    pub active_editor_override: Option<(usize, Cue)>,
    pub is_working_copy: bool,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DualEditorSavedOutcome {
    pub path: PathBuf,
    pub cues: Vec<Cue>,
    pub saved_raw: Vec<u8>,
}

fn is_symlink_or_reparse(path: &Path) -> bool {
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

fn atomic_restore_bytes(path: &Path, original: &[u8]) -> Result<(), String> {
    if is_symlink_or_reparse(path) {
        return Err("Dosya sembolik bağlantıya dönüştürülmüş.".to_owned());
    }
    let parent = path.parent().unwrap_or_else(|| Path::new("."));
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let temp = parent.join(format!(".mediasist-rollback-{nanos:x}.tmp"));
    let res = (|| {
        exclusive_write_fsync(&temp, original).map_err(|e| e.to_string())?;
        fs::rename(&temp, path).map_err(|e| e.to_string())
    })();
    let _ = fs::remove_file(&temp);
    res
}

/// Guarded two-column save with full preflight validation and rollback on partial failure.
/// Mirrors `DualStudio.py::save_editors()`.
pub fn save_dual_editors(
    columns: &[DualEditorSaveColumn],
) -> Result<Vec<DualEditorSavedOutcome>, String> {
    save_dual_editors_with_writer(columns, save_srt_in_place)
}

pub fn save_dual_editors_with_writer<W>(
    columns: &[DualEditorSaveColumn],
    mut writer: W,
) -> Result<Vec<DualEditorSavedOutcome>, String>
where
    W: FnMut(&Path, &[u8], &[Cue]) -> Result<Vec<u8>, String>,
{
    if columns.is_empty() {
        return Err("Önce altyazı ekleyin.".to_owned());
    }

    let mut plans: Vec<(&Path, &[u8], Vec<Cue>)> = Vec::with_capacity(columns.len());
    let mut seen_keys = HashSet::new();

    for col in columns {
        if col.is_working_copy {
            return Err(
                "Çalışma kopyalarını önce her sütundaki SRT olarak kaydet ile dosyaya aktarın."
                    .to_owned(),
            );
        }
        if is_symlink_or_reparse(&col.path) || !col.path.is_file() {
            let name = col
                .path
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("altyazi.srt");
            return Err(format!(
                "Altyazı dışarıdan değişmiş; hiçbir dosya kaydedilmedi: {name}"
            ));
        }
        let canon = fs::canonicalize(&col.path).unwrap_or_else(|_| col.path.clone());
        let key = canon.to_string_lossy().to_lowercase();
        if !seen_keys.insert(key) {
            return Err("Aynı altyazı iki sütunda birden kaydedilemez.".to_owned());
        }
        let disk_bytes = fs::read(&col.path).map_err(|_| {
            let name = col
                .path
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("altyazi.srt");
            format!("Altyazı dışarıdan değişmiş; hiçbir dosya kaydedilmedi: {name}")
        })?;
        if disk_bytes != col.saved_raw {
            let name = col
                .path
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("altyazi.srt");
            return Err(format!(
                "Altyazı dışarıdan değişmiş; hiçbir dosya kaydedilmedi: {name}"
            ));
        }

        let mut effective_cues = col.cues.clone();
        if let Some((active_row, ref override_cue)) = col.active_editor_override
            && active_row < effective_cues.len()
        {
            effective_cues[active_row] = override_cue.clone();
        }
        validate_cues(&effective_cues)?;
        let (_, enc) = decode(&col.saved_raw)?;
        for cue in &effective_cues {
            encode_with_encoding(&cue.text, enc)?;
        }
        plans.push((&col.path, &col.saved_raw, effective_cues));
    }

    type WrittenColumnRecord<'a> = (&'a Path, &'a [u8], Vec<Cue>, Vec<u8>);
    let mut written: Vec<WrittenColumnRecord<'_>> = Vec::with_capacity(plans.len());
    for (path, original, cues) in plans {
        match writer(path, original, &cues) {
            Ok(payload) => written.push((path, original, cues, payload)),
            Err(err) => {
                let mut failed_rollbacks = Vec::new();
                for (w_path, w_orig, _, w_payload) in written.iter().rev() {
                    let can_restore = !is_symlink_or_reparse(w_path)
                        && fs::read(w_path).is_ok_and(|cur| cur == *w_payload);
                    if !can_restore || atomic_restore_bytes(w_path, w_orig).is_err() {
                        failed_rollbacks.push(w_path.to_string_lossy().into_owned());
                    }
                }
                if !failed_rollbacks.is_empty() {
                    return Err(format!(
                        "Kaydetme tamamlanamadı. Geri alınamayan dosyaları kontrol edin: {} ({err})",
                        failed_rollbacks.join(", ")
                    ));
                }
                return Err(err);
            }
        }
    }

    Ok(written
        .into_iter()
        .map(|(path, _, cues, payload)| DualEditorSavedOutcome {
            path: path.to_path_buf(),
            cues,
            saved_raw: payload,
        })
        .collect())
}

/// Faz 6 localhost endpoint validator. Mirrors `Faz6AltyaziOnerileri.py::LocalEndpoint`.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct LocalEndpoint {
    pub url: String,
    pub model: String,
}

impl LocalEndpoint {
    pub fn parse(url: &str, model: &str) -> Result<Self, String> {
        let Some(rest) = url.strip_prefix("http://") else {
            return Err(
                "Yalnızca açıkça belirtilen localhost HTTP sohbet API uç noktası desteklenir."
                    .to_owned(),
            );
        };
        if rest.contains('?') || rest.contains('#') {
            return Err(
                "Yalnızca açıkça belirtilen localhost HTTP sohbet API uç noktası desteklenir."
                    .to_owned(),
            );
        }
        let (authority, path) = rest.split_once('/').ok_or_else(|| {
            "Yalnızca açıkça belirtilen localhost HTTP sohbet API uç noktası desteklenir."
                .to_owned()
        })?;
        if authority.contains('@') {
            return Err(
                "Yalnızca açıkça belirtilen localhost HTTP sohbet API uç noktası desteklenir."
                    .to_owned(),
            );
        }
        let (host, port_str) = if let Some(stripped) = authority.strip_prefix('[') {
            let (ipv6, after_bracket) = stripped.split_once(']').ok_or_else(|| {
                "Yerel API için sayısal localhost IP adresi kullanın (127.0.0.1 veya ::1)."
                    .to_owned()
            })?;
            let port_part = after_bracket.strip_prefix(':').ok_or_else(|| {
                "Yalnızca açıkça belirtilen localhost HTTP sohbet API uç noktası desteklenir."
                    .to_owned()
            })?;
            (ipv6, port_part)
        } else {
            authority.split_once(':').ok_or_else(|| {
                "Yalnızca açıkça belirtilen localhost HTTP sohbet API uç noktası desteklenir."
                    .to_owned()
            })?
        };
        if host != "127.0.0.1" && host != "::1" {
            return Err(
                "Yerel API için sayısal localhost IP adresi kullanın (127.0.0.1 veya ::1)."
                    .to_owned(),
            );
        }
        let port: u32 = port_str.parse().map_err(|_| {
            "Yalnızca açıkça belirtilen localhost HTTP sohbet API uç noktası desteklenir."
                .to_owned()
        })?;
        if !(1..=65535).contains(&port) {
            return Err(
                "Yalnızca açıkça belirtilen localhost HTTP sohbet API uç noktası desteklenir."
                    .to_owned(),
            );
        }
        let full_path = format!("/{}", path.trim_end_matches('/'));
        if full_path != "/api/chat" && full_path != "/v1/chat/completions" {
            return Err(
                "Yalnızca açıkça belirtilen localhost HTTP sohbet API uç noktası desteklenir."
                    .to_owned(),
            );
        }
        if model.is_empty()
            || model.chars().count() > 120
            || model.chars().any(|c| (c as u32) < 32)
        {
            return Err("Geçerli bir yerel model adı girin.".to_owned());
        }
        Ok(Self {
            url: url.to_owned(),
            model: model.to_owned(),
        })
    }
}

fn py_splitlines_count(s: &str) -> usize {
    if s.is_empty() {
        return 0;
    }
    let normalized = s.replace("\r\n", "\n").replace('\r', "\n");
    let without_trailing = normalized.strip_suffix('\n').unwrap_or(&normalized);
    without_trailing.split('\n').count()
}

/// Faz 6 proposal validator ensuring line count & tag structure match original.
/// Mirrors `Faz6AltyaziOnerileri.py::validate_proposal()`.
pub fn validate_proposal(original: &str, proposed: &str) -> Result<String, String> {
    if proposed.trim().is_empty() || proposed.chars().count() > 5000 {
        return Err("Öneri boş veya çok uzun.".to_owned());
    }
    if py_splitlines_count(original) != py_splitlines_count(proposed.trim()) {
        return Err("Öneri kaynak altyazının satır düzenini değiştirdi.".to_owned());
    }
    let tag_re =
        Regex::new(r"(?i)</?(?:i|b|u|font)(?:\s+[^<>]*)?>").expect("valid static regex");
    let name_re = Regex::new(r"(?i)^</?([a-z]+)").expect("valid static regex");

    let extract_structure = |value: &str| -> Result<Vec<String>, String> {
        let mut tokens = Vec::new();
        let mut stack: Vec<String> = Vec::new();
        for m in tag_re.find_iter(value) {
            let token = m.as_str();
            let caps = name_re.captures(token).unwrap();
            let name = caps[1].to_ascii_lowercase();
            if token.starts_with("</") {
                if stack.last() != Some(&name) {
                    return Err(
                        "Öneride altyazı biçimlendirme etiketlerinin sırası bozuk.".to_owned(),
                    );
                }
                stack.pop();
            } else {
                stack.push(name);
            }
            tokens.push(token.to_lowercase());
        }
        if !stack.is_empty() {
            return Err("Öneride altyazı biçimlendirme etiketi kapanmıyor.".to_owned());
        }
        Ok(tokens)
    };

    if extract_structure(original)? != extract_structure(proposed)? {
        return Err("Öneri altyazı biçimlendirme yapısını değiştirdi.".to_owned());
    }
    Ok(proposed.trim().to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cue_timeline_and_overlap_suggestions_and_dual_save_rollback_work() {
        let cues = vec![
            Cue {
                start: 1000,
                end: 2150,
                text: "Kısa cümle".into(),
            },
            Cue {
                start: 2000,
                end: 3500,
                text: "İkinci cümle".into(),
            },
        ];
        let tl = CueTimeline::new(&cues);
        assert_eq!(tl.active(2050).len(), 2);
        assert_eq!(tl.active(3500).len(), 0);

        let (fixed, rem) = suggest_overlap_fixes(&cues, 10, 300).unwrap();
        assert_eq!(fixed[0].end, 1990);
        assert!(rem.is_empty());

        // Dual save rollback test: if 2nd file fails to write, 1st file is restored byte-for-byte!
        let tmp = std::env::temp_dir().join(format!(
            "mediasist_dual_save_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();
        let f1 = tmp.join("bir.srt");
        let f2 = tmp.join("iki.srt");
        let orig1 = b"1\r\n00:00:01,000 --> 00:00:02,000\r\nEski 1\r\n".to_vec();
        let orig2 = b"1\r\n00:00:01,000 --> 00:00:02,000\r\nEski 2\r\n".to_vec();
        fs::write(&f1, &orig1).unwrap();
        fs::write(&f2, &orig2).unwrap();

        let cols = vec![
            DualEditorSaveColumn {
                path: f1.clone(),
                saved_raw: orig1.clone(),
                cues: vec![Cue {
                    start: 1000,
                    end: 2000,
                    text: "Yeni 1".into(),
                }],
                active_editor_override: None,
                is_working_copy: false,
            },
            DualEditorSaveColumn {
                path: f2.clone(),
                saved_raw: orig2.clone(),
                cues: vec![Cue {
                    start: 1000,
                    end: 2000,
                    text: "Yeni 2".into(),
                }],
                active_editor_override: None,
                is_working_copy: false,
            },
        ];

        let mut call_count = 0;
        let err = save_dual_editors_with_writer(&cols, |path, raw, c| {
            call_count += 1;
            if call_count == 1 {
                save_srt_in_place(path, raw, c)
            } else {
                Err("İkinci sütun yazma hatası simülasyonu".into())
            }
        });
        assert!(err.is_err());
        assert_eq!(fs::read(&f1).unwrap(), orig1);
        assert_eq!(fs::read(&f2).unwrap(), orig2);

        // Normal dual save succeeds on both
        let saved = save_dual_editors(&cols).unwrap();
        assert_eq!(saved.len(), 2);
        assert!(String::from_utf8(fs::read(&f1).unwrap()).unwrap().contains("Yeni 1"));
        assert!(String::from_utf8(fs::read(&f2).unwrap()).unwrap().contains("Yeni 2"));

        // LocalEndpoint & proposal validation
        assert!(LocalEndpoint::parse("http://127.0.0.1:11434/api/chat", "qwen2.5").is_ok());
        assert!(LocalEndpoint::parse("http://[::1]:8080/v1/chat/completions", "llama3").is_ok());
        assert!(LocalEndpoint::parse("https://api.openai.com/v1/chat/completions", "gpt").is_err());
        assert!(validate_proposal("<i>Hello</i>\nWorld", "<i>Merhaba</i>\nDünya").is_ok());
        assert!(validate_proposal("<i>Hello</i>\nWorld", "Merhaba\nDünya").is_err());

        let _ = fs::remove_dir_all(&tmp);
    }
}
