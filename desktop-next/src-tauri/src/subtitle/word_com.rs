//! Optional Microsoft Word COM spell & grammar check (`WordBaglanti.py` & `WordDenetim.py` parity).
//! Runs out-of-process via hidden PowerShell (`CREATE_NO_WINDOW`), always quits `Word.Application`,
//! and never mutates the subtitle file on disk.
#![cfg(windows)]

use super::{model::Cue, turkish_dictionary::NativeTurkishProposal};
use crate::media::process;
use std::{
    fs,
    path::PathBuf,
    process::Command,
    sync::atomic::AtomicBool,
    time::Duration,
};

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct WordDiagnosisDto {
    pub available: bool,
    pub turkish_proofing: bool,
    pub status: String,
    pub detail: String,
}

const DIAGNOSE_PS1: &str = r#"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$app = $null
try {
    $app = New-Object -ComObject Word.Application
    $app.Visible = $false
    $app.DisplayAlerts = 0
    $ver = [string]$app.Version
    $dict = $app.Languages.Item(1055).ActiveSpellingDictionary
    $hasTr = ($null -ne $dict)
    @{
        ok = $true
        hasTr = $hasTr
        version = $ver
        dictName = if ($hasTr) { [string]$dict.Name } else { "" }
    } | ConvertTo-Json -Compress
} catch {
    $hr = if ($_.Exception.HResult) { [int]$_.Exception.HResult } else { 0 }
    @{
        ok = $false
        hresult = $hr
        error = $_.Exception.Message
    } | ConvertTo-Json -Compress
} finally {
    if ($null -ne $app) {
        try { $app.Quit() } catch {}
    }
}
"#;

const INSPECT_PS1: &str = r#"
param([string]$InputJsonPath)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$items = Get-Content -LiteralPath $InputJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
$app = $null
$doc = $null
try {
    $app = New-Object -ComObject Word.Application
    $app.Visible = $false
    $app.DisplayAlerts = 0
    $dict = $app.Languages.Item(1055).ActiveSpellingDictionary
    if ($null -eq $dict) {
        @{ ok = $false; hresult = 1055; error = "Word Türkçe yazım denetimi sözlüğü (1055) yüklü değil." } | ConvertTo-Json -Compress
        exit 0
    }
    $doc = $app.Documents.Add()
    $findings = New-Object System.Collections.Generic.List[object]
    foreach ($item in $items) {
        $text = [string]$item.text
        if ([string]::IsNullOrWhiteSpace($text)) { continue }
        $doc.Content.Text = $text
        $doc.Content.LanguageID = 1055
        $doc.Content.NoProofing = 0
        foreach ($err in $doc.SpellingErrors) {
            $phrase = [string]$err.Text
            if ([string]::IsNullOrWhiteSpace($phrase)) { continue }
            $sugs = New-Object System.Collections.Generic.List[string]
            $list = $err.GetSpellingSuggestions()
            foreach ($s in $list) {
                if ($sugs.Count -ge 5) { break }
                $sugs.Add([string]$s.Name)
            }
            $findings.Add(@{
                cue = [int]$item.cue
                category = "WORD YAZIM"
                phrase = $phrase
                choices = $sugs
            })
        }
    }
    @{ ok = $true; findings = $findings } | ConvertTo-Json -Compress -Depth 5
} catch {
    $hr = if ($_.Exception.HResult) { [int]$_.Exception.HResult } else { 0 }
    @{ ok = $false; hresult = $hr; error = $_.Exception.Message } | ConvertTo-Json -Compress
} finally {
    if ($null -ne $doc) {
        try { $doc.Close(0) } catch {}
    }
    if ($null -ne $app) {
        try { $app.Quit() } catch {}
    }
}
"#;

fn powershell_exe() -> PathBuf {
    std::env::var_os("SystemRoot")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(r"C:\Windows"))
        .join(r"System32\WindowsPowerShell\v1.0\powershell.exe")
}

fn map_com_failure(hresult: i64, fallback: &str) -> (String, String) {
    match hresult as i32 {
        -2147221164 => (
            "Microsoft Word COM kaydı bulunamadı".to_owned(),
            "Bu bilgisayarda masaüstü Microsoft Word kurulu değil veya COM bileşeni kayıtlı değil. Yerleşik Türkçe sözlük denetimi kullanılmaya devam edebilir.".to_owned(),
        ),
        -2147024891 => (
            "Microsoft Word COM erişimi engellendi".to_owned(),
            "Windows izinleri veya güvenlik ilkesi Word otomasyonunu engelledi.".to_owned(),
        ),
        1055 => (
            "Türkçe yazım denetimi paketi eksik".to_owned(),
            "Microsoft Word kurulu ancak Türkçe (1055) yazım denetimi sözlüğü etkin değil.".to_owned(),
        ),
        _ => (
            "Microsoft Word bağlantısı kurulamadı".to_owned(),
            fallback.to_owned(),
        ),
    }
}

pub fn diagnose_word_com(cancel: &AtomicBool) -> WordDiagnosisDto {
    let mut cmd = Command::new(powershell_exe());
    cmd.args(["-NoProfile", "-NonInteractive", "-Command", DIAGNOSE_PS1]);
    let Ok(out) = process::run(cmd, Duration::from_secs(35), 256 * 1024, cancel) else {
        return WordDiagnosisDto {
            available: false,
            turkish_proofing: false,
            status: "Microsoft Word denetlenemedi".to_owned(),
            detail: "COM tanı işlemi zaman aşımına uğradı veya çalıştırılamadı.".to_owned(),
        };
    };
    let Ok(val) = serde_json::from_slice::<serde_json::Value>(&out.stdout) else {
        return WordDiagnosisDto {
            available: false,
            turkish_proofing: false,
            status: "Microsoft Word COM kaydı bulunamadı".to_owned(),
            detail: "Yerleşik Türkçe TDK sözlük denetimi Word gerektirmeden kullanılabilir.".to_owned(),
        };
    };
    if val["ok"].as_bool() == Some(true) {
        let has_tr = val["hasTr"].as_bool() == Some(true);
        let ver = val["version"].as_str().unwrap_or("?");
        if has_tr {
            WordDiagnosisDto {
                available: true,
                turkish_proofing: true,
                status: format!("Microsoft Word {ver} hazır (Türkçe sözlük etkin)"),
                detail: "İsteğe bağlı Word yazım denetimi çalıştırılabilir.".to_owned(),
            }
        } else {
            WordDiagnosisDto {
                available: true,
                turkish_proofing: false,
                status: format!("Microsoft Word {ver} bulundu · Türkçe sözlük eksik"),
                detail: "Word içinde Türkçe yazım denetleme dil paketi etkinleştirilmeli.".to_owned(),
            }
        }
    } else {
        let hr = val["hresult"].as_i64().unwrap_or(0);
        let err = val["error"].as_str().unwrap_or("Word otomasyonu başlatılamadı.");
        let (status, detail) = map_com_failure(hr, err);
        WordDiagnosisDto {
            available: false,
            turkish_proofing: false,
            status,
            detail,
        }
    }
}

pub fn inspect_cues_with_word(
    cues: &[Cue],
    cancel: &AtomicBool,
) -> Result<Vec<NativeTurkishProposal>, String> {
    if cues.is_empty() {
        return Ok(Vec::new());
    }
    let tag_re = regex::Regex::new(r"<[^>]*>|\{\\[^}]*\}").unwrap();
    let payload: Vec<serde_json::Value> = cues
        .iter()
        .enumerate()
        .take(2_500)
        .map(|(idx, c)| {
            let clean = tag_re.replace_all(&c.text, "").into_owned();
            serde_json::json!({ "cue": idx, "text": clean })
        })
        .collect();

    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let temp_dir = std::env::temp_dir();
    let input_path = temp_dir.join(format!("mediasist-word-in-{nanos:x}.json"));
    let script_path = temp_dir.join(format!("mediasist-word-run-{nanos:x}.ps1"));
    fs::write(&input_path, serde_json::to_vec(&payload).map_err(|e| e.to_string())?)
        .map_err(|e| format!("Word geçici verisi yazılamadı: {e}"))?;
    fs::write(&script_path, INSPECT_PS1)
        .map_err(|e| format!("Word betiği hazırlanamadı: {e}"))?;

    let mut cmd = Command::new(powershell_exe());
    cmd.args(["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"])
        .arg(&script_path)
        .arg(&input_path);
    let run_res = process::run(cmd, Duration::from_secs(120), 4 * 1024 * 1024, cancel);
    let _ = fs::remove_file(&input_path);
    let _ = fs::remove_file(&script_path);

    let out = run_res.map_err(|e| format!("Word denetimi tamamlanamadı: {e:?}"))?;
    let val: serde_json::Value = serde_json::from_slice(&out.stdout)
        .map_err(|_| "Word yanıtı çözümlenemedi.".to_owned())?;
    if val["ok"].as_bool() != Some(true) {
        let hr = val["hresult"].as_i64().unwrap_or(0);
        let err = val["error"].as_str().unwrap_or("Word denetimi başarısız oldu.");
        let (status, detail) = map_com_failure(hr, err);
        return Err(format!("{status}: {detail}"));
    }

    let mut proposals = Vec::new();
    if let Some(arr) = val["findings"].as_array() {
        for item in arr {
            let Some(cue_idx) = item["cue"].as_u64().map(|v| v as usize) else {
                continue;
            };
            let Some(cue) = cues.get(cue_idx) else {
                continue;
            };
            let phrase = item["phrase"].as_str().unwrap_or("").trim().to_owned();
            if phrase.is_empty() {
                continue;
            }
            let choices: Vec<String> = item["choices"]
                .as_array()
                .map(|a| {
                    a.iter()
                        .filter_map(|v| v.as_str().map(str::trim))
                        .filter(|s| !s.is_empty())
                        .map(str::to_owned)
                        .collect()
                })
                .unwrap_or_default();
            let hit_positions: Vec<(usize, usize)> = cue
                .text
                .match_indices(&phrase)
                .map(|(s, m)| (s, s + m.len()))
                .collect();
            let (start, end, note) = if hit_positions.len() == 1 {
                (
                    hit_positions[0].0 as i64,
                    hit_positions[0].1 as i64,
                    "Microsoft Word yazım önerisi; özel isim/film adı olup olmadığını kontrol edin.".to_owned(),
                )
            } else {
                (
                    -1,
                    -1,
                    "İfade satırda birden fazla geçtiği veya etiket içerdiği için yalnız bilgi amaçlıdır.".to_owned(),
                )
            };
            let index = proposals.len();
            proposals.push(NativeTurkishProposal {
                index,
                cue: cue_idx,
                category: item["category"].as_str().unwrap_or("WORD YAZIM").to_owned(),
                phrase,
                choices,
                start,
                end,
                decision: "Beklet".to_owned(),
                replacement: String::new(),
                note,
            });
        }
    }
    Ok(proposals)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn maps_known_word_com_hresults_cleanly() {
        let (s1, _) = map_com_failure(-2147221164, "REGDB_E_CLASSNOTREG");
        assert!(s1.contains("COM kaydı bulunamadı"));
        let (s2, _) = map_com_failure(-2147024891, "E_ACCESSDENIED");
        assert!(s2.contains("engellendi"));
    }
}
