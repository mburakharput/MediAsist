/// Read-only Python compatibility oracle adapter for Turkish dictionary/TDK rules
/// (`OnarmaOnizleme.Review.load`, `YazimIncelemeOzet.yazim_bulgulari`).
///
/// Per `MIGRATION_PLAN.md` Stage 8 & `FEATURE_INVENTORY.md` SUB-04:
/// retains `uygulama/Sozluk` and `OnarmaOnizleme.py` as the authoritative rule
/// oracle while keeping source SRTs read-only under a Windows handle lease.
use super::compare::QualityFinding;
use crate::{
    file_safety::open_existing_file,
    media::{process, remux::sha256_bytes},
};
use std::{
    fs,
    path::Path,
    process::Command,
    sync::atomic::AtomicBool,
    time::Duration,
};

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TurkishProposalDto {
    pub index: usize,
    pub cue: usize,
    pub category: String,
    pub phrase: String,
    pub choices: Vec<String>,
    pub decision: String,
    pub replacement: String,
    pub note: String,
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TurkishReviewReport {
    pub sha256: String,
    pub proposals: Vec<TurkishProposalDto>,
    pub review_findings: Vec<QualityFinding>,
}

const ORACLE_SCRIPT: &str = r#"
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import OnarmaOnizleme, YazimIncelemeOzet

rev = OnarmaOnizleme.Review.load(Path(sys.argv[2]))
props = []
for idx, p in enumerate(rev.proposals):
    props.append({
        "index": idx,
        "cue": p.cue,
        "category": p.category,
        "phrase": p.phrase,
        "choices": list(p.choices),
        "decision": p.decision,
        "replacement": p.replacement,
        "note": p.note,
    })
findings = []
for b in YazimIncelemeOzet.yazim_bulgulari(rev):
    findings.append({
        "tur": "yazim_uyarisi",
        "baslangicMs": b.baslangic_ms,
        "bitisMs": b.bitis_ms,
        "aciklama": b.aciklama,
        "hedefSatirlari": list(b.hedef_satirlari),
        "onem": b.onem,
    })
sys.stdout.buffer.write(json.dumps({"proposals": props, "reviewFindings": findings}, ensure_ascii=False).encode("utf-8"))
"#;

pub fn inspect_turkish_review_with_oracle(
    python_exe: &Path,
    uygulama_dir: &Path,
    root: &Path,
    relative: &str,
    cancel: &AtomicBool,
) -> Result<TurkishReviewReport, String> {
    if !Path::new(relative)
        .extension()
        .is_some_and(|e| e.eq_ignore_ascii_case("srt"))
    {
        return Err("Türkçe denetimi yalnız SRT altyazıları için desteklenir.".to_owned());
    }
    let _lease = open_existing_file(root, relative)
        .map_err(|_| "Kaynak SRT dosyası açılamadı.".to_owned())?;
    let full = root.join(relative);
    let before_bytes = fs::read(&full).map_err(|e| format!("SRT okunamadı: {e}"))?;
    let initial_sha = sha256_bytes(&before_bytes);

    let mut command = Command::new(python_exe);
    command.env_clear().env("PYTHONUTF8", "1");
    if let Some(system_root) = std::env::var_os("SystemRoot") {
        command.env("SystemRoot", system_root);
    }
    command
        .args(["-I", "-B", "-c", ORACLE_SCRIPT])
        .arg(uygulama_dir)
        .arg(&full);

    let output = process::run(command, Duration::from_secs(60), 8 * 1024 * 1024, cancel)
        .map_err(|e| format!("Türkçe denetim motoru hatası: {e:?}"))?;

    let after_bytes = fs::read(&full).map_err(|e| format!("SRT doğrulanamadı: {e}"))?;
    if after_bytes != before_bytes {
        return Err("Kaynak SRT denetim sırasında değişti.".to_owned());
    }

    let parsed: serde_json::Value = serde_json::from_slice(&output.stdout)
        .map_err(|e| format!("Türkçe denetim yanıtı geçersiz: {e}"))?;
    let proposals: Vec<TurkishProposalDto> = serde_json::from_value(
        parsed
            .get("proposals")
            .cloned()
            .unwrap_or_else(|| serde_json::json!([])),
    )
    .map_err(|e| format!("Öneri listesi çözümlenemedi: {e}"))?;
    let review_findings: Vec<QualityFinding> = serde_json::from_value(
        parsed
            .get("reviewFindings")
            .cloned()
            .unwrap_or_else(|| serde_json::json!([])),
    )
    .map_err(|e| format!("Yazım bulguları çözümlenemedi: {e}"))?;

    Ok(TurkishReviewReport {
        sha256: initial_sha,
        proposals,
        review_findings,
    })
}
