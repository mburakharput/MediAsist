//! Timing analysis for a 100 Hz speech mask. The offset search follows
//! `MediAsistFFT.py`, adapted from Stephen Macke's MIT-licensed ffsubsync
//! (copyright 2019). See `tasarim/lisanslar/ffsubsync/LICENSE`.
use super::{Cue, validate_cues};
use std::sync::atomic::{AtomicBool, Ordering};

const RATE: usize = 100;
const MAX_LAG: usize = 120 * RATE;
const MAX_SAMPLES: usize = 8 * 3600 * RATE;
const SCALES: [f64; 7] = [1.0, 25.0 / 24.0, 24.0 / 25.0, 1.001, 1000.0 / 1001.0,
    25.0 / (24000.0 / 1001.0), (24000.0 / 1001.0) / 25.0];

#[derive(Debug, PartialEq)]
pub enum Alignment {
    Review(Vec<&'static str>),
    Aligned,
    Proposal { scale: f64, offset_ms: i64, cues: Vec<Cue> },
}

fn check_cancel(cancel: &AtomicBool) -> Result<(), String> {
    if cancel.load(Ordering::Relaxed) {
        return Err("Ses senkron analizi iptal edildi.".into());
    }
    Ok(())
}

fn tick(ms: i64, scale: f64, offset: i64) -> i64 {
    ((ms as f64 / 1000.0 * scale + offset as f64 / RATE as f64) * RATE as f64)
        .round_ties_even() as i64
}

fn subtitle_mask(cues: &[Cue], length: usize, scale: f64, offset: i64) -> Vec<u8> {
    let mut mask = vec![0; length];
    for cue in cues {
        let first = tick(cue.start, scale, offset).clamp(0, length as i64) as usize;
        let last = tick(cue.end, scale, offset).clamp(0, length as i64) as usize;
        if first < last {
            mask[first..last].fill(1);
        }
    }
    mask
}

fn product([ar, ai]: [f64; 2], [br, bi]: [f64; 2]) -> [f64; 2] {
    [ar * br - ai * bi, ar * bi + ai * br]
}

fn fft(data: &mut [[f64; 2]], inverse: bool, cancel: &AtomicBool) -> Result<(), String> {
    let len = data.len();
    let mut reversed = 0;
    for index in 1..len {
        if index % 65_536 == 0 {
            check_cancel(cancel)?;
        }
        let mut bit = len / 2;
        while reversed & bit != 0 {
            reversed ^= bit;
            bit /= 2;
        }
        reversed ^= bit;
        if index < reversed {
            data.swap(index, reversed);
        }
    }
    let mut width = 2;
    while width <= len {
        check_cancel(cancel)?;
        let sign = if inverse { 1.0 } else { -1.0 };
        let angle = sign * std::f64::consts::TAU / width as f64;
        let (sin, cos) = angle.sin_cos();
        for block in data.chunks_exact_mut(width) {
            let mut weight = [1.0, 0.0];
            let (left, right) = block.split_at_mut(width / 2);
            for (a, b) in left.iter_mut().zip(right) {
                let [r, i] = product(*b, weight);
                *b = [a[0] - r, a[1] - i];
                *a = [a[0] + r, a[1] + i];
                weight = product(weight, [cos, sin]);
            }
        }
        width *= 2;
    }
    Ok(())
}

fn signed(sample: u8) -> [f64; 2] {
    [if sample == 0 { -1.0 } else { 1.0 }, 0.0]
}

fn best_offset(
    mask: &[u8], reference: &[[f64; 2]], workspace: &mut [[f64; 2]], cancel: &AtomicBool,
) -> Result<i64, String> {
    workspace.fill([0.0, 0.0]);
    let size = workspace.len();
    for (slot, &sample) in workspace[size - mask.len()..].iter_mut().zip(mask) {
        *slot = signed(sample);
    }
    fft(workspace, false, cancel)?;
    for (output, &ref_bin) in workspace.iter_mut().zip(reference) {
        *output = product(*output, ref_bin);
    }
    // The inverse scale is constant and does not affect the winning lag.
    fft(workspace, true, cancel)?;
    let center = size - 1 - mask.len();
    let start = center.saturating_sub(MAX_LAG);
    let end = (center + MAX_LAG).min(size);
    let mut best = start;
    for index in start + 1..end {
        if workspace[index][0] > workspace[best][0] + 0.001 {
            best = index;
        }
    }
    Ok(center as i64 - best as i64)
}

fn activity(mask: &[u8]) -> f64 {
    mask.iter().map(|&sample| usize::from(sample)).sum::<usize>() as f64 / mask.len() as f64
}

fn correlation(a: &[u8], b: &[u8]) -> f64 {
    debug_assert_eq!(a.len(), b.len());
    if a.len() < 100 {
        return 0.0;
    }
    let (ones_a, ones_b, overlap) = a.iter().zip(b).fold((0u64, 0u64, 0u64), |(sa, sb, sc), (&x, &y)| {
        (sa + u64::from(x), sb + u64::from(y), sc + u64::from(x & y))
    });
    let n = a.len() as f64;
    let pa = ones_a as f64 / n;
    let pb = ones_b as f64 / n;
    let variance_a = pa * (1.0 - pa);
    let variance_b = pb * (1.0 - pb);
    if variance_a < 0.0009 || variance_b < 0.0009 {
        return 0.0;
    }
    (overlap as f64 / n - pa * pb) / (variance_a * variance_b).sqrt()
}

fn local_windows(
    speech: &[u8], aligned: &[u8], start: usize, end: usize, cancel: &AtomicBool,
) -> Result<(usize, bool), String> {
    let span = end.saturating_sub(start);
    let mut from = start;
    let mut windows = 0;
    let mut consistent = true;
    for index in 0..5 {
        check_cancel(cancel)?;
        let to = from + span / 5 + usize::from(index < span % 5);
        let a = &speech[from..to];
        let b = &aligned[from..to];
        from = to;
        if a.len() < 30 * RATE || !(0.04 < activity(a) && activity(a) < 0.9)
            || !(0.04 < activity(b) && activity(b) < 0.9) {
            continue;
        }
        let trim = 2 * RATE;
        let a_trimmed = &a[trim..a.len() - trim];
        let mut candidates = Vec::with_capacity(81);
        for offset in (-(trim as i64)..=trim as i64).step_by(5) {
            check_cancel(cancel)?;
            let left = (trim as i64 - offset) as usize;
            let right = left + a_trimmed.len();
            candidates.push((correlation(a_trimmed, &b[left..right]), offset));
        }
        let peak = candidates.iter().map(|(score, _)| *score).fold(f64::NEG_INFINITY, f64::max);
        let residual = candidates.into_iter().filter(|(score, _)| *score >= peak - 0.015)
            .min_by_key(|(_, offset)| offset.abs()).expect("nonempty residual search").1;
        windows += 1;
        consistent &= residual.abs() <= 35 && correlation(a, b) >= 0.35;
    }
    Ok((windows, consistent))
}

/// Scores a binary speech mask at 100 samples per second. This is an
/// analysis step and never saves subtitle or media files.
pub fn assess(cues: &[Cue], speech: &[u8], cancel: &AtomicBool) -> Result<Alignment, String> {
    check_cancel(cancel)?;
    if cues.len() < 60 || cues.last().unwrap().end.saturating_sub(cues[0].start) < 300_000 {
        return Ok(Alignment::Review(vec!["En az 60 satır ve 5 dakika gerekli."]));
    }
    validate_cues(cues)?;
    if cues.windows(2).any(|pair| pair[0].start > pair[1].start) {
        return Ok(Alignment::Review(vec!["Altyazı zaman sırası bozuk."]));
    }
    let length = speech.len();
    if length > MAX_SAMPLES || speech.iter().any(|&sample| sample > 1) {
        return Err("Geçersiz konuşma verisi veya 8 saat sınırı aşıldı.".into());
    }
    if speech.iter().filter(|&&sample| sample == 1).count() < 30 * RATE {
        return Ok(Alignment::Review(vec!["Yeterli konuşma tespit edilmedi."]));
    }
    let before = correlation(speech, &subtitle_mask(cues, length, 1.0, 0));
    let fft_size = (2 * length).next_power_of_two();
    let mut reference = vec![[0.0, 0.0]; fft_size];
    for (slot, &sample) in reference[fft_size - length..].iter_mut().zip(speech.iter().rev()) {
        *slot = signed(sample);
    }
    fft(&mut reference, false, cancel)?;
    let mut workspace = vec![[0.0, 0.0]; fft_size];
    let mut proposals = Vec::with_capacity(SCALES.len());
    for scale in SCALES {
        check_cancel(cancel)?;
        let offset = best_offset(&subtitle_mask(cues, length, scale, 0), &reference, &mut workspace, cancel)?;
        let score = correlation(speech, &subtitle_mask(cues, length, scale, offset));
        proposals.push((score, scale, offset));
    }
    drop((workspace, reference));
    let best = proposals.iter().map(|(score, _, _)| *score).fold(f64::NEG_INFINITY, f64::max);
    let (score, scale, offset) = proposals.into_iter().filter(|(score, _, _)| *score >= best - 0.015)
        .min_by(|a, b| (a.1 - 1.0).abs().total_cmp(&(b.1 - 1.0).abs()).then_with(|| b.0.total_cmp(&a.0)))
        .expect("at least one synchronization model");
    let offset_ms = offset * 10;
    let transformed = |ms: i64| ms as f64 * scale + offset_ms as f64;
    let mut reasons = Vec::new();
    if score < 0.55 { reasons.push("Ses–metin zaman uyumu yeterince güçlü değil."); }
    if offset.unsigned_abs() > (MAX_LAG - 2 * RATE) as u64 { reasons.push("Kayma arama sınırında."); }
    if cues.iter().any(|cue| transformed(cue.start) < 0.0) { reasons.push("Sonuçta negatif zaman oluşuyor."); }
    if cues.iter().any(|cue| transformed(cue.end) > (length * 10 + 500) as f64) {
        reasons.push("Altyazı video süresini aşıyor; farklı kurgu olabilir.");
    }
    let start = tick(cues[0].start, scale, offset).clamp(0, length as i64) as usize;
    let end = tick(cues.last().unwrap().end, scale, offset).clamp(0, length as i64) as usize;
    let aligned = subtitle_mask(cues, length, scale, offset);
    let (windows, consistent) = local_windows(speech, &aligned, start, end, cancel)?;
    if windows < 4 { reasons.push("Yeterli bölgesel doğrulama penceresi yok."); }
    else if !consistent { reasons.push("Bölgesel kontroller tutarsız; farklı kurgu veya değişken kayma olabilir."); }
    for delta in [-1000, -500, -200, 200, 500, 1000] {
        check_cancel(cancel)?;
        if score - correlation(speech, &subtitle_mask(cues, length, scale, offset + delta)) < 0.04 {
            reasons.push("Birden fazla zaman kayması benzer uyum veriyor.");
            break;
        }
    }
    let changed = cues.iter().any(|cue| (cue.start as f64 * (scale - 1.0) + offset_ms as f64).abs() > 150.0);
    if changed && score - before < 0.08 { reasons.push("Önerilen düzeltme yeterli iyileşme sağlamıyor."); }
    if !reasons.is_empty() {
        return Ok(Alignment::Review(reasons));
    }
    if !changed {
        return Ok(Alignment::Aligned);
    }
    let cues: Vec<Cue> = cues.iter().map(|cue| Cue {
        start: transformed(cue.start).round_ties_even() as i64,
        end: transformed(cue.end).round_ties_even() as i64,
        text: cue.text.clone(),
    }).collect();
    validate_cues(&cues)?;
    Ok(Alignment::Proposal { scale, offset_ms, cues })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_sparse_or_silent_data_and_honors_cancellation() {
        let cues: Vec<_> = (0..80).map(|index| Cue { start: index * 5000, end: index * 5000 + 2000,
            text: "Örnek".into() }).collect();
        let cancel = AtomicBool::new(false);
        assert!(matches!(assess(&cues[..20], &[], &cancel).unwrap(), Alignment::Review(_)));
        assert!(matches!(assess(&cues, &[0; 3000], &cancel).unwrap(), Alignment::Review(_)));
        cancel.store(true, Ordering::Relaxed);
        assert!(assess(&cues, &[], &cancel).is_err());
    }

    #[test]
    #[ignore = "requires MEDIASIST_TEST_PYTHON with NumPy and the local Python source tree"]
    fn speech_mask_alignment_matches_python_for_shift_drift_and_wrong_episode() {
        let python = std::env::var_os("MEDIASIST_TEST_PYTHON").unwrap();
        let project = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        let output = std::process::Command::new(python).arg("-I").arg("-B").arg("-c").arg(r#"
import json, sys
sys.path.insert(0, sys.argv[1])
import numpy as np
import OtomatikSenkron as s
rng = np.random.default_rng(452)
cues = []
start = 5000
for i in range(120):
    start += int(rng.integers(1400,6000))
    end = start + int(rng.integers(900,2600))
    cues.append(dict(start=start,end=end,text=f"Satır {i+1}"))
    start = end
speech = s.mask(cues, round((cues[-1]['end']/1000+10)*s.RATE))
other = np.repeat(rng.integers(0,2,len(speech)//100+1),100)[:len(speech)]
def change(scale, offset):
    return [dict(c,start=round(c['start']*scale+offset),end=round(c['end']*scale+offset)) for c in cues]
payload = []
for name, sub, audio in [('shift',change(1,6000),speech), ('drift',change(25/24,2000),speech),
                          ('aligned',cues,speech), ('wrong',cues,other)]:
    result = s.assess(sub, audio)
    payload.append(dict(name=name,cues=sub,speech=''.join(map(str,audio.astype(int))),
                        state=result['state'],offset=result.get('offset'),scale=result.get('scale'),
                        expected=result.get('cues')))
print(json.dumps(payload, ensure_ascii=True))
"#).arg(project.join("uygulama")).output().unwrap();
        assert!(output.status.success(), "{}", String::from_utf8_lossy(&output.stderr));
        let cases: Vec<serde_json::Value> = serde_json::from_slice(&output.stdout).unwrap();
        for case in cases {
            let cues: Vec<Cue> = serde_json::from_value(case["cues"].clone()).unwrap();
            let speech = case["speech"].as_str().unwrap().bytes().map(|value| value - b'0').collect::<Vec<_>>();
            let actual = assess(&cues, &speech, &AtomicBool::new(false)).unwrap();
            match case["state"].as_str().unwrap() {
                "Kayda uygun" => {
                    let Alignment::Proposal { scale, offset_ms, cues } = actual else {
                        panic!("{}: {actual:?}", case["name"]);
                    };
                    assert!((scale - case["scale"].as_f64().unwrap()).abs() < 1e-12);
                    assert_eq!(offset_ms, (case["offset"].as_f64().unwrap() * 1000.0).round() as i64);
                    let expected: Vec<Cue> = serde_json::from_value(case["expected"].clone()).unwrap();
                    assert_eq!(cues, expected);
                }
                "Uyumlu görünüyor" => assert_eq!(actual, Alignment::Aligned),
                "İnceleme gerekli" => assert!(matches!(actual, Alignment::Review(_)), "{actual:?}"),
                state => panic!("Unknown Python alignment state: {state}"),
            }
        }
    }
}
