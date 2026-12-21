/// Read-only temporal subtitle comparison, missing-translation candidates,
/// constant-offset & FPS/edit preflight checks, quality findings, and shared review merge.
///
/// Mirrors: `AltyaziKarsilastirma.py`, `EksikCeviriAnalizi.py`,
///          `SenkronizasyonOnKontrol.py`, `KurguFpsOnKontrol.py`,
///          `AltyaziKaliteRaporu.py`, `OrtakInceleme.py`.
use super::{
    model::{Cue, diagnose_issues},
    studio::suggest_overlap_fixes,
};
use regex::Regex;
use std::{
    cmp::Reverse,
    collections::{BTreeMap, BTreeSet, BinaryHeap, HashMap, HashSet},
    sync::LazyLock,
};

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SubtitleMatch {
    pub kaynak: Vec<usize>,
    pub hedef: Vec<usize>,
    pub durum: String,
    pub guven: String,
    pub baslangic_ms: i64,
    pub bitis_ms: i64,
}

impl SubtitleMatch {
    /// 1-based dictionary matching `Eslesme.as_dict()`.
    pub fn to_python_dict(&self) -> serde_json::Value {
        serde_json::json!({
            "kaynak_satirlari": self.kaynak.iter().map(|i| i + 1).collect::<Vec<_>>(),
            "hedef_satirlari": self.hedef.iter().map(|i| i + 1).collect::<Vec<_>>(),
            "durum": self.durum,
            "guven": self.guven,
            "baslangic_ms": self.baslangic_ms,
            "bitis_ms": self.bitis_ms,
        })
    }
}

/// Python-compatible round-half-to-even for finite `f64`.
pub fn round_f64_ties_even(value: f64) -> i64 {
    value.round_ties_even() as i64
}

pub fn check_sorted_cues(cues: &[Cue]) -> Result<(), String> {
    let mut previous: i64 = -1;
    for cue in cues {
        if cue.start < 0 || cue.end <= cue.start || cue.start < previous {
            return Err("Geçersiz veya sırasız altyazı zamanları.".to_owned());
        }
        previous = cue.start;
    }
    Ok(())
}

/// Mirrors `AltyaziKarsilastirma.py::karsilastir()`.
pub fn compare_subtitles(
    kaynak: &[Cue],
    hedef: &[Cue],
    kayma_ms: i64,
    olcek: f64,
    esik: f64,
    azami_grup: usize,
    manuel_noktalar: &[(usize, usize)],
) -> Result<Vec<SubtitleMatch>, String> {
    check_sorted_cues(kaynak)?;
    check_sorted_cues(hedef)?;

    for &(i, j) in manuel_noktalar {
        if i >= kaynak.len() || j >= hedef.len() {
            return Err("Manuel eşleştirme noktası geçersiz.".to_owned());
        }
    }
    let mut anchors = manuel_noktalar.to_vec();
    anchors.sort_unstable();
    for pair in anchors.windows(2) {
        if pair[0].0 >= pair[1].0 || pair[0].1 >= pair[1].1 {
            return Err("Manuel eşleştirmeler tekrar edemez veya çaprazlanamaz.".to_owned());
        }
    }

    if !anchors.is_empty() {
        let mut output = Vec::new();
        let mut prev_a: isize = -1;
        let mut prev_b: isize = -1;
        for (i, j) in anchors {
            let start_a = (prev_a + 1) as usize;
            let start_b = (prev_b + 1) as usize;
            let segment = compare_subtitles(
                &kaynak[start_a..i],
                &hedef[start_b..j],
                kayma_ms,
                olcek,
                esik,
                azami_grup,
                &[],
            )?;
            for item in segment {
                output.push(SubtitleMatch {
                    kaynak: item.kaynak.into_iter().map(|k| k + start_a).collect(),
                    hedef: item.hedef.into_iter().map(|k| k + start_b).collect(),
                    durum: item.durum,
                    guven: item.guven,
                    baslangic_ms: item.baslangic_ms,
                    bitis_ms: item.bitis_ms,
                });
            }
            let t = round_f64_ties_even((hedef[j].start as f64) * olcek + (kayma_ms as f64));
            let u = round_f64_ties_even((hedef[j].end as f64) * olcek + (kayma_ms as f64));
            output.push(SubtitleMatch {
                kaynak: vec![i],
                hedef: vec![j],
                durum: "eslesti".to_owned(),
                guven: "orta".to_owned(),
                baslangic_ms: kaynak[i].start.min(t),
                bitis_ms: kaynak[i].end.max(u),
            });
            prev_a = i as isize;
            prev_b = j as isize;
        }
        let start_a = (prev_a + 1) as usize;
        let start_b = (prev_b + 1) as usize;
        let tail = compare_subtitles(
            &kaynak[start_a..],
            &hedef[start_b..],
            kayma_ms,
            olcek,
            esik,
            azami_grup,
            &[],
        )?;
        for item in tail {
            output.push(SubtitleMatch {
                kaynak: item.kaynak.into_iter().map(|k| k + start_a).collect(),
                hedef: item.hedef.into_iter().map(|k| k + start_b).collect(),
                durum: item.durum,
                guven: item.guven,
                baslangic_ms: item.baslangic_ms,
                bitis_ms: item.bitis_ms,
            });
        }
        output.sort_by_key(|x| (x.baslangic_ms, x.bitis_ms));
        return Ok(output);
    }

    if !olcek.is_finite()
        || !(0.8..=1.2).contains(&olcek)
        || !(esik > 0.0 && esik <= 1.0)
        || azami_grup < 1
    {
        return Err("Karşılaştırma parametreleri geçersiz.".to_owned());
    }

    let a: Vec<(i64, i64)> = kaynak.iter().map(|c| (c.start, c.end)).collect();
    let b: Vec<(i64, i64)> = hedef
        .iter()
        .map(|c| {
            (
                round_f64_ties_even((c.start as f64) * olcek + (kayma_ms as f64)),
                round_f64_ties_even((c.end as f64) * olcek + (kayma_ms as f64)),
            )
        })
        .collect();

    let mut edges: Vec<BTreeSet<usize>> = vec![BTreeSet::new(); a.len()];
    let mut reverse: Vec<BTreeSet<usize>> = vec![BTreeSet::new(); b.len()];

    let mut events: Vec<(i64, usize, usize, i64)> = Vec::with_capacity(a.len() + b.len());
    for (i, &(s, e)) in a.iter().enumerate() {
        events.push((s, 0, i, e));
    }
    for (j, &(s, e)) in b.iter().enumerate() {
        events.push((s, 1, j, e));
    }
    events.sort_unstable();

    let mut active: [BTreeMap<usize, i64>; 2] = [BTreeMap::new(), BTreeMap::new()];
    let mut expiry: [BinaryHeap<Reverse<(i64, usize)>>; 2] =
        [BinaryHeap::new(), BinaryHeap::new()];

    for (start, side, index, end) in events {
        for k in [0, 1] {
            while let Some(&Reverse((exp, expired_idx))) = expiry[k].peek() {
                if exp <= start {
                    expiry[k].pop();
                    active[k].remove(&expired_idx);
                } else {
                    break;
                }
            }
        }
        let other_side = 1 - side;
        for (&other, &other_end) in &active[other_side] {
            let intersection = end.min(other_end) - start;
            let other_start = if side == 0 { b[other].0 } else { a[other].0 };
            let shorter = (end - start).min(other_end - other_start);
            if shorter > 0
                && intersection > 0
                && (intersection as f64) / (shorter as f64) >= esik
            {
                let (i, j) = if side == 0 {
                    (index, other)
                } else {
                    (other, index)
                };
                edges[i].insert(j);
                reverse[j].insert(i);
            }
        }
        active[side].insert(index, end);
        expiry[side].push(Reverse((end, index)));
    }

    let mut seen_a: HashSet<usize> = HashSet::new();
    let mut seen_b: HashSet<usize> = HashSet::new();
    let mut groups: Vec<SubtitleMatch> = Vec::new();

    for first in 0..a.len() {
        if seen_a.contains(&first) {
            continue;
        }
        let mut pending: Vec<(u8, usize)> = vec![(0, first)];
        let mut aa: BTreeSet<usize> = BTreeSet::new();
        let mut bb: BTreeSet<usize> = BTreeSet::new();
        while let Some((side, idx)) = pending.pop() {
            if side == 0 {
                if !aa.insert(idx) {
                    continue;
                }
                for &j in &edges[idx] {
                    pending.push((1, j));
                }
            } else {
                if !bb.insert(idx) {
                    continue;
                }
                for &i in &reverse[idx] {
                    pending.push((0, i));
                }
            }
        }
        seen_a.extend(&aa);
        seen_b.extend(&bb);

        let min_s = aa
            .iter()
            .map(|&i| a[i].0)
            .chain(bb.iter().map(|&j| b[j].0))
            .min()
            .unwrap_or(0);
        let max_e = aa
            .iter()
            .map(|&i| a[i].1)
            .chain(bb.iter().map(|&j| b[j].1))
            .max()
            .unwrap_or(0);

        let (status, confidence) = if bb.is_empty() {
            ("kaynak_eksik", "yok")
        } else if aa.len() > azami_grup
            || bb.len() > azami_grup
            || (aa.len() > 1 && bb.len() > 1)
        {
            ("belirsiz", "dusuk")
        } else {
            let mut covered: i64 = 0;
            for &i in &aa {
                for &j in &bb {
                    covered += (a[i].1.min(b[j].1) - a[i].0.max(b[j].0)).max(0);
                }
            }
            let duration = (max_e - min_s).max(1);
            let ratio = ((covered as f64) / (duration as f64)).min(1.0);
            let conf = if ratio >= 0.7 {
                "yuksek"
            } else if ratio >= 0.4 {
                "orta"
            } else {
                "dusuk"
            };
            let st = if ratio >= 0.4 { "eslesti" } else { "belirsiz" };
            (st, conf)
        };

        groups.push(SubtitleMatch {
            kaynak: aa.into_iter().collect(),
            hedef: bb.into_iter().collect(),
            durum: status.to_owned(),
            guven: confidence.to_owned(),
            baslangic_ms: min_s,
            bitis_ms: max_e,
        });
    }

    for (j, &(s, e)) in b.iter().enumerate() {
        if !seen_b.contains(&j) {
            groups.push(SubtitleMatch {
                kaynak: Vec::new(),
                hedef: vec![j],
                durum: "hedef_fazla".to_owned(),
                guven: "yok".to_owned(),
                baslangic_ms: s,
                bitis_ms: e,
            });
        }
    }

    let fallback_key = vec![a.len()];
    groups.sort_by(|x, y| {
        let kx = if x.kaynak.is_empty() {
            &fallback_key
        } else {
            &x.kaynak
        };
        let ky = if y.kaynak.is_empty() {
            &fallback_key
        } else {
            &y.kaynak
        };
        (x.baslangic_ms, x.bitis_ms, kx).cmp(&(y.baslangic_ms, y.bitis_ms, ky))
    });

    Ok(groups)
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TranslationCandidate {
    pub eslesme_indisi: usize,
    pub tur: String,
    pub aciklama: String,
    pub kaynak_satirlari: Vec<usize>,
    pub hedef_satirlari: Vec<usize>,
    pub baslangic_ms: i64,
    pub bitis_ms: i64,
}

impl TranslationCandidate {
    /// 1-based dictionary matching `IncelemeAdayi.as_dict()`.
    pub fn to_python_dict(&self) -> serde_json::Value {
        serde_json::json!({
            "eslesme_indisi": self.eslesme_indisi,
            "tur": self.tur,
            "aciklama": self.aciklama,
            "kaynak_satirlari": self.kaynak_satirlari.iter().map(|i| i + 1).collect::<Vec<_>>(),
            "hedef_satirlari": self.hedef_satirlari.iter().map(|i| i + 1).collect::<Vec<_>>(),
            "baslangic_ms": self.baslangic_ms,
            "bitis_ms": self.bitis_ms,
        })
    }
}

/// Mirrors `EksikCeviriAnalizi.py::adaylari_bul()`.
pub fn find_missing_translation_candidates(
    eslesmeler: &[SubtitleMatch],
    en_az_sure_ms: i64,
    belirsizleri_dahil_et: bool,
) -> Result<Vec<TranslationCandidate>, String> {
    if !(0..=60_000).contains(&en_az_sure_ms) {
        return Err("Asgari süre 0 ile 60000 ms arasında olmalı.".to_owned());
    }
    let mut results = Vec::new();
    for (idx, entry) in eslesmeler.iter().enumerate() {
        if entry.durum == "kaynak_eksik" && !entry.kaynak.is_empty() {
            if entry.bitis_ms - entry.baslangic_ms < en_az_sure_ms {
                continue;
            }
            results.push(TranslationCandidate {
                eslesme_indisi: idx,
                tur: "olasi_eksik_ceviri".to_owned(),
                aciklama: "Kaynak altyazı satırının hedefte zaman bakımından karşılığı bulunamadı. Farklı kurgu, FPS veya zaman kayması olasılığını kontrol edin.".to_owned(),
                kaynak_satirlari: entry.kaynak.clone(),
                hedef_satirlari: entry.hedef.clone(),
                baslangic_ms: entry.baslangic_ms,
                bitis_ms: entry.bitis_ms,
            });
        } else if belirsizleri_dahil_et && entry.durum == "belirsiz" {
            results.push(TranslationCandidate {
                eslesme_indisi: idx,
                tur: "eslesme_belirsiz".to_owned(),
                aciklama: "Zaman aralıkları birden fazla satırla örtüşüyor veya eşleşme zayıf. Eksik çeviri sonucuna varmadan önce iki tarafı inceleyin.".to_owned(),
                kaynak_satirlari: entry.kaynak.clone(),
                hedef_satirlari: entry.hedef.clone(),
                baslangic_ms: entry.baslangic_ms,
                bitis_ms: entry.bitis_ms,
            });
        }
    }
    Ok(results)
}

/// Mirrors `EksikCeviriAnalizi.py::belirsizlikle_isaretle()`.
pub fn mark_candidates_uncertain(
    adaylar: &[TranslationCandidate],
    sabit_kayma_suphesi: bool,
    zaman_tabani_suphesi: bool,
) -> Vec<TranslationCandidate> {
    if !sabit_kayma_suphesi && !zaman_tabani_suphesi {
        return adaylar.to_vec();
    }
    let mut reason = String::new();
    if sabit_kayma_suphesi {
        reason.push_str("Sabit kayma");
    }
    if zaman_tabani_suphesi {
        if !reason.is_empty() {
            reason.push_str(" / ");
        }
        reason.push_str("FPS veya farklı kurgu");
    }
    let desc = format!(
        "{reason} şüphesi: bu boşluk henüz eksik çeviri sayılamaz. Zamanlamayı doğrulayıp yeniden karşılaştırın."
    );
    adaylar
        .iter()
        .map(|a| {
            if a.tur == "olasi_eksik_ceviri" {
                let mut copy = a.clone();
                copy.tur = "eslesme_belirsiz".to_owned();
                copy.aciklama = desc.clone();
                copy
            } else {
                a.clone()
            }
        })
        .collect()
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct OffsetSuggestion {
    pub kayma_ms: i64,
    pub baslangicta_eslesen: usize,
    pub onerilen_eslesen: usize,
    pub aciklama: String,
}

fn count_strong_matches(matches: &[SubtitleMatch]) -> usize {
    matches
        .iter()
        .filter(|e| e.durum == "eslesti" && (e.guven == "yuksek" || e.guven == "orta"))
        .map(|e| e.kaynak.len())
        .sum()
}

/// Conservative constant-offset preflight. Mirrors `SenkronizasyonOnKontrol.py::olasi_sabit_kayma()`.
pub fn detect_constant_offset(
    kaynak: &[Cue],
    hedef: &[Cue],
    olcek: f64,
    mevcut_kayma_ms: i64,
) -> Result<Option<OffsetSuggestion>, String> {
    check_sorted_cues(kaynak)?;
    check_sorted_cues(hedef)?;
    if kaynak.len() < 4 || hedef.len() < 4 || kaynak.len() > 2500 || hedef.len() > 2500 {
        return Ok(None);
    }
    let baseline =
        count_strong_matches(&compare_subtitles(kaynak, hedef, mevcut_kayma_ms, olcek, 0.35, 4, &[])?);

    let mut durations: HashMap<i64, usize> = HashMap::new();
    for a in kaynak.iter().take(35) {
        let duration_a = (a.end - a.start) as f64;
        for b in hedef.iter().take(35) {
            let scaled = ((b.end - b.start) as f64) * olcek;
            if (duration_a - scaled).abs() > 250.0 {
                continue;
            }
            let offset =
                round_f64_ties_even(((a.start as f64) - (b.start as f64) * olcek) / 100.0) * 100;
            if offset.abs() > 120_000 || (offset - mevcut_kayma_ms).abs() < 500 {
                continue;
            }
            *durations.entry(offset).or_insert(0) += 1;
        }
    }

    let mut options: Vec<(isize, i64, i64)> = durations
        .into_iter()
        .filter(|&(_, count)| count >= 3)
        .map(|(offset, count)| (-(count as isize), offset.abs(), offset))
        .collect();
    options.sort_unstable();
    options.truncate(24);

    let mut best: Option<(usize, i64)> = None;
    for (_, _, offset) in options {
        let match_count =
            count_strong_matches(&compare_subtitles(kaynak, hedef, offset, olcek, 0.35, 4, &[])?);
        if match_count < baseline + 3
            || match_count < 4
            || (match_count as f64) / (kaynak.len() as f64) < 0.6
        {
            continue;
        }
        let candidate_rank = (match_count as isize, -offset.abs());
        let replace = match best {
            None => true,
            Some((b_count, b_off)) => candidate_rank > (b_count as isize, -b_off.abs()),
        };
        if replace {
            best = Some((match_count, offset));
        }
    }

    Ok(best.map(|(matched, offset)| OffsetSuggestion {
        kayma_ms: offset,
        baslangicta_eslesen: baseline,
        onerilen_eslesen: matched,
        aciklama: "Olası sabit zaman kayması. Eksik çeviri sonucu vermeden önce öneriyi önizleyin; farklı kurgu veya FPS farkı olabilir.".to_owned(),
    }))
}

#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct TimebaseWarning {
    pub tur: String,
    pub aciklama: String,
    pub onerilen_olcek: Option<f64>,
    pub kaynak_eslesme: usize,
    pub onerilen_eslesme: usize,
}

fn median_f64(values: &[i64]) -> f64 {
    let mut sorted = values.to_vec();
    sorted.sort_unstable();
    let mid = sorted.len() / 2;
    if sorted.len().is_multiple_of(2) {
        (sorted[mid - 1] as f64 + sorted[mid] as f64) / 2.0
    } else {
        sorted[mid] as f64
    }
}

fn spread_from_median(values: &[i64]) -> f64 {
    let center = median_f64(values);
    values
        .iter()
        .map(|&v| (v as f64 - center).abs())
        .fold(0.0_f64, f64::max)
}

/// Mirrors `KurguFpsOnKontrol.py::zaman_tabani_uyarilari()`.
pub fn detect_timebase_warnings(
    kaynak: &[Cue],
    hedef: &[Cue],
    mevcut_olcek: f64,
    kayma_ms: i64,
) -> Result<Vec<TimebaseWarning>, String> {
    check_sorted_cues(kaynak)?;
    check_sorted_cues(hedef)?;
    if !mevcut_olcek.is_finite() || !(0.8..=1.2).contains(&mevcut_olcek) {
        return Err("Zaman ölçeği veya kayması geçersiz.".to_owned());
    }
    if kaynak.len() < 8 || hedef.len() < 8 || kaynak.len() > 600 || hedef.len() > 600 {
        return Ok(Vec::new());
    }
    let max_len = kaynak.len().max(hedef.len());
    let diff_len = kaynak.len().abs_diff(hedef.len());
    if diff_len > 2usize.max((0.08 * (max_len as f64)) as usize) {
        return Ok(Vec::new());
    }

    let normal =
        count_strong_matches(&compare_subtitles(kaynak, hedef, kayma_ms, mevcut_olcek, 0.35, 4, &[])?);
    let mut result = Vec::new();

    let scales: [(&str, f64); 4] = [
        ("25 → 24", 25.0 / 24.0),
        ("24 → 25", 24.0 / 25.0),
        ("23.976 → 25", (24000.0 / 1001.0) / 25.0),
        ("25 → 23.976", 25.0 / (24000.0 / 1001.0)),
    ];

    if (mevcut_olcek - 1.0).abs() < 1e-9 && kayma_ms == 0 {
        let mut best_fps: Option<(usize, &str, f64)> = None;
        for (name, scale) in scales {
            let score =
                count_strong_matches(&compare_subtitles(kaynak, hedef, 0, scale, 0.35, 4, &[])?);
            if score >= normal + 4
                && score >= 6
                && (score as f64) / (kaynak.len() as f64) >= 0.7
                && best_fps.is_none_or(|(bs, _, _)| score > bs)
            {
                best_fps = Some((score, name, scale));
            }
        }
        if let Some((score, label, scale)) = best_fps {
            result.push(TimebaseWarning {
                tur: "fps_suphesi".to_owned(),
                aciklama: format!(
                    "Olası FPS zaman tabanı farkı ({label}, ölçek {scale:.6}). Önce video FPS değerlerini ve dosya sürümlerini doğrulayın; bu yalnızca bir inceleme önerisidir."
                ),
                onerilen_olcek: Some(scale),
                kaynak_eslesme: normal,
                onerilen_eslesme: score,
            });
        }
    }

    let count = kaynak.len().min(hedef.len());
    if count >= 10
        && result.is_empty()
        && (mevcut_olcek - 1.0).abs() < 1e-9
        && kayma_ms == 0
        && kaynak.len() == hedef.len()
    {
        let mut first = Vec::new();
        let mut second = Vec::new();
        for idx in 0..count {
            let a = &kaynak[idx];
            let b = &hedef[idx];
            if ((a.end - a.start) - (b.end - b.start)).abs() > 250 {
                continue;
            }
            if idx < count / 2 {
                first.push(a.start - b.start);
            } else {
                second.push(a.start - b.start);
            }
        }
        if first.len() >= 4
            && second.len() >= 4
            && spread_from_median(&first) <= 300.0
            && spread_from_median(&second) <= 300.0
            && (median_f64(&first) - median_f64(&second)).abs() >= 2000.0
        {
            result.push(TimebaseWarning {
                tur: "farkli_kurgu_suphesi".to_owned(),
                aciklama: "Altyazının farklı bölümlerinde farklı zaman kaymaları var. Farklı kurgu, kesilmiş sahne veya parça bazlı senkronizasyon olabilir; eksik çeviri adaylarını doğrulamadan değerlendirmeyin.".to_owned(),
                onerilen_olcek: None,
                kaynak_eslesme: 0,
                onerilen_eslesme: 0,
            });
        }
    }

    Ok(result)
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct QualityFinding {
    pub tur: String,
    pub baslangic_ms: i64,
    pub bitis_ms: i64,
    pub aciklama: String,
    pub hedef_satirlari: Vec<usize>,
    pub onem: String,
}

fn severity_for(kind: &str) -> &'static str {
    match kind {
        "Zaman çakışması" | "Sıra dışı zaman" => "Yüksek",
        "Hızlı okuma" | "Uzun satır" | "Çok kısa gösterim" | "Biçimlendirme etiketi" => "Orta",
        "Tekrarlanan metin" | "Yetersiz boşluk" => "Düşük",
        _ => "Bilgi",
    }
}

fn has_unmatched_formatting_tag(text: &str) -> bool {
    static MARKUP: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(r"(?i)</?(?:i|b|u|font)\b[^>]*>").expect("valid static regex")
    });
    static TAG: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(r"(?i)^<(/?)(i|b|u|font)\b[^>]*>$").expect("valid static regex")
    });
    let mut stack: Vec<String> = Vec::new();
    for m in MARKUP.find_iter(text) {
        let Some(caps) = TAG.captures(m.as_str()) else {
            continue;
        };
        let closing = !caps[1].is_empty();
        let tag = caps[2].to_ascii_lowercase();
        if closing {
            if stack.last() != Some(&tag) {
                return true;
            }
            stack.pop();
        } else {
            stack.push(tag);
        }
    }
    !stack.is_empty()
}

/// Mirrors `AltyaziKaliteRaporu.py::kalite_bulgulari()`.
pub fn quality_findings(cues: &[Cue]) -> Result<Vec<QualityFinding>, String> {
    for cue in cues {
        if cue.start < 0 || cue.end <= cue.start {
            return Err("Geçersiz altyazı satırı; kalite analizi yapılmadı.".to_owned());
        }
    }
    let warnings = diagnose_issues(cues);
    let proposal = suggest_overlap_fixes(cues, 10, 300).ok().map(|(after, _)| after);

    let mut result = Vec::new();
    for (i, list) in warnings {
        let cue = &cues[i];
        let mut seen = HashSet::new();
        for kind in list {
            if !seen.insert(kind.clone()) {
                continue;
            }
            let mut explanation = format!("{kind} — satırı videoyla karşılaştırarak inceleyin.");
            if kind == "Zaman çakışması"
                && let Some(ref prop) = proposal
                && prop[i] != *cue
            {
                explanation.push_str(
                    " Güvenli çakışma aracı bu satır için zaman önerisi üretebiliyor; uygulama onay gerektirir.",
                );
            }
            result.push(QualityFinding {
                onem: severity_for(&kind).to_owned(),
                tur: kind,
                baslangic_ms: cue.start,
                bitis_ms: cue.end,
                aciklama: explanation,
                hedef_satirlari: vec![i],
            });
        }
    }

    for (i, cue) in cues.iter().enumerate() {
        if cue.end - cue.start < 500 {
            result.push(QualityFinding {
                tur: "Çok kısa gösterim".to_owned(),
                baslangic_ms: cue.start,
                bitis_ms: cue.end,
                aciklama: "Altyazı 500 ms altında görünüyor; izleyerek okunabilirliğini kontrol edin."
                    .to_owned(),
                hedef_satirlari: vec![i],
                onem: "Orta".to_owned(),
            });
        }
        if has_unmatched_formatting_tag(&cue.text) {
            result.push(QualityFinding {
                tur: "Biçimlendirme etiketi".to_owned(),
                baslangic_ms: cue.start,
                bitis_ms: cue.end,
                aciklama: "Açılan/kapanan i, b, u veya font etiketi eşleşmiyor; metni inceleyin."
                    .to_owned(),
                hedef_satirlari: vec![i],
                onem: "Orta".to_owned(),
            });
        }
        if i > 0
            && crate::subtitle::model::cue_position_key(&cue.text)
                == crate::subtitle::model::cue_position_key(&cues[i - 1].text)
        {
            let gap = cue.start - cues[i - 1].end;
            if (0..80).contains(&gap) {
                result.push(QualityFinding {
                    tur: "Yetersiz boşluk".to_owned(),
                    baslangic_ms: cue.start,
                    bitis_ms: cue.end,
                    aciklama: "Önceki altyazıyla aradaki boşluk 80 ms altında; oynatımda inceleyin."
                        .to_owned(),
                    hedef_satirlari: vec![i],
                    onem: "Düşük".to_owned(),
                });
            }
        }
    }

    Ok(result)
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct SpeechGapCandidate {
    pub baslangic_ms: i64,
    pub bitis_ms: i64,
    pub aciklama: Option<String>,
    pub riskler: Vec<String>,
    pub inceleme_durumu: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ReviewRecord {
    pub tur: String,
    pub kaynak: String,
    pub baslangic_ms: i64,
    pub bitis_ms: i64,
    pub aciklama: String,
    pub kaynak_satirlari: Vec<usize>,
    pub hedef_satirlari: Vec<usize>,
    pub baglantili: bool,
    pub onem: String,
    pub inceleme_durumu: String,
    pub kalite_turu: String,
}

/// Mirrors `OrtakInceleme.py::birlestir()`.
pub fn merge_review_records(
    karsilastirma: &[TranslationCandidate],
    konusma: &[SpeechGapCandidate],
    kalite: &[QualityFinding],
    yazim: &[QualityFinding],
    yakinlik_ms: i64,
) -> Result<Vec<ReviewRecord>, String> {
    if !(0..=5000).contains(&yakinlik_ms) {
        return Err("Zaman yakınlığı geçersiz.".to_owned());
    }
    let mut rows = Vec::new();
    for entry in karsilastirma {
        if entry.baslangic_ms < 0 || entry.bitis_ms <= entry.baslangic_ms {
            return Err("Karşılaştırma adayı zamanı geçersiz.".to_owned());
        }
        if entry.tur != "olasi_eksik_ceviri" && entry.tur != "eslesme_belirsiz" {
            return Err("Karşılaştırma adayı türü geçersiz.".to_owned());
        }
        rows.push(ReviewRecord {
            tur: entry.tur.clone(),
            kaynak: "Kaynak SRT karşılaştırması".to_owned(),
            baslangic_ms: entry.baslangic_ms,
            bitis_ms: entry.bitis_ms,
            aciklama: entry.aciklama.clone(),
            kaynak_satirlari: entry.kaynak_satirlari.clone(),
            hedef_satirlari: entry.hedef_satirlari.clone(),
            baglantili: false,
            onem: String::new(),
            inceleme_durumu: "bekliyor".to_owned(),
            kalite_turu: String::new(),
        });
    }

    for entry in konusma {
        if entry.baslangic_ms < 0 || entry.bitis_ms <= entry.baslangic_ms {
            return Err("Konuşma adayı zamanı geçersiz.".to_owned());
        }
        let mut desc = entry
            .aciklama
            .clone()
            .filter(|s| !s.is_empty())
            .unwrap_or_else(|| "Konuşma aralığı incelemesi.".to_owned());
        if !entry.riskler.is_empty() {
            desc.push(' ');
            desc.push_str(&entry.riskler.join(" "));
        }
        rows.push(ReviewRecord {
            tur: "altyazisiz_konusma_adayi".to_owned(),
            kaynak: "Video konuşma analizi".to_owned(),
            baslangic_ms: entry.baslangic_ms,
            bitis_ms: entry.bitis_ms,
            aciklama: desc,
            kaynak_satirlari: Vec::new(),
            hedef_satirlari: Vec::new(),
            baglantili: false,
            onem: String::new(),
            inceleme_durumu: entry
                .inceleme_durumu
                .clone()
                .unwrap_or_else(|| "bekliyor".to_owned()),
            kalite_turu: String::new(),
        });
    }

    for entry in kalite {
        if entry.baslangic_ms < 0 || entry.bitis_ms <= entry.baslangic_ms {
            return Err("Kalite bulgusu zamanı geçersiz.".to_owned());
        }
        rows.push(ReviewRecord {
            tur: "kalite_uyarisi".to_owned(),
            kaynak: "Mevcut kalite denetimi".to_owned(),
            baslangic_ms: entry.baslangic_ms,
            bitis_ms: entry.bitis_ms,
            aciklama: entry.aciklama.clone(),
            kaynak_satirlari: Vec::new(),
            hedef_satirlari: entry.hedef_satirlari.clone(),
            baglantili: false,
            onem: entry.onem.clone(),
            inceleme_durumu: "bekliyor".to_owned(),
            kalite_turu: entry.tur.clone(),
        });
    }

    for entry in yazim {
        if entry.baslangic_ms < 0 || entry.bitis_ms <= entry.baslangic_ms {
            return Err("Yazım bulgusu zamanı geçersiz.".to_owned());
        }
        rows.push(ReviewRecord {
            tur: "yazim_uyarisi".to_owned(),
            kaynak: "Mevcut Türkçe denetimi".to_owned(),
            baslangic_ms: entry.baslangic_ms,
            bitis_ms: entry.bitis_ms,
            aciklama: entry.aciklama.clone(),
            kaynak_satirlari: Vec::new(),
            hedef_satirlari: entry.hedef_satirlari.clone(),
            baglantili: false,
            onem: entry.onem.clone(),
            inceleme_durumu: "bekliyor".to_owned(),
            kalite_turu: String::new(),
        });
    }

    let compare_ix: Vec<usize> = rows
        .iter()
        .enumerate()
        .filter(|(_, r)| r.kaynak == "Kaynak SRT karşılaştırması")
        .map(|(i, _)| i)
        .collect();
    let speech_ix: Vec<usize> = rows
        .iter()
        .enumerate()
        .filter(|(_, r)| r.kaynak == "Video konuşma analizi")
        .map(|(i, _)| i)
        .collect();

    let mut linked = HashSet::new();
    for &i in &compare_ix {
        for &j in &speech_ix {
            let a = &rows[i];
            let b = &rows[j];
            if a.baslangic_ms.max(b.baslangic_ms) <= a.bitis_ms.min(b.bitis_ms) + yakinlik_ms {
                linked.insert(i);
                linked.insert(j);
            }
        }
    }
    for i in linked {
        rows[i].baglantili = true;
    }

    rows.sort_by(|a, b| {
        (a.baslangic_ms, a.bitis_ms, &a.kaynak).cmp(&(b.baslangic_ms, b.bitis_ms, &b.kaynak))
    });
    Ok(rows)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn compares_subtitles_finds_candidates_and_detects_offset_and_quality() {
        let src = vec![
            Cue { start: 1000, end: 2500, text: "Line 1".into() },
            Cue { start: 3000, end: 4800, text: "Line 2".into() },
            Cue { start: 6000, end: 7500, text: "Line 3".into() },
            Cue { start: 9000, end: 10800, text: "Line 4".into() },
            Cue { start: 12000, end: 13500, text: "Missing in TR".into() },
        ];
        let tr_shifted = vec![
            Cue { start: 3000, end: 4500, text: "Satır 1".into() },
            Cue { start: 5000, end: 6800, text: "Satır 2".into() },
            Cue { start: 8000, end: 9500, text: "Satır 3".into() },
            Cue { start: 11000, end: 12800, text: "Satır 4".into() },
        ];

        // Detect constant -2000ms shift on target
        let shift = detect_constant_offset(&src, &tr_shifted, 1.0, 0)
            .unwrap()
            .expect("detects -2000ms shift");
        assert_eq!(shift.kayma_ms, -2000);
        assert_eq!(shift.onerilen_eslesen, 4);

        // Compare after applying -2000ms shift -> 4 matched, 1 missing candidate!
        let matches = compare_subtitles(&src, &tr_shifted, -2000, 1.0, 0.35, 4, &[]).unwrap();
        let candidates = find_missing_translation_candidates(&matches, 500, true).unwrap();
        assert_eq!(candidates.len(), 1);
        assert_eq!(candidates[0].tur, "olasi_eksik_ceviri");
        assert_eq!(candidates[0].kaynak_satirlari, vec![4]);

        // Quality + review merge co-occurrence
        let q = quality_findings(&[Cue {
            start: 1000,
            end: 1300,
            text: "<i>Kapanmayan".into(),
        }])
        .unwrap();
        assert!(q.iter().any(|f| f.tur == "Çok kısa gösterim"));
        assert!(q.iter().any(|f| f.tur == "Biçimlendirme etiketi"));

        let speech = vec![SpeechGapCandidate {
            baslangic_ms: 12100,
            bitis_ms: 13400,
            aciklama: None,
            riskler: Vec::new(),
            inceleme_durumu: None,
        }];
        let merged = merge_review_records(&candidates, &speech, &q, &[], 500).unwrap();
        assert_eq!(merged.iter().filter(|r| r.baglantili).count(), 2);
    }
}
