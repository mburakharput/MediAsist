/// Bounded, read-only FFmpeg waveform summary and cue-boundary proposal helper.
///
/// Mirrors `SesDalgaFormu.py`: 4000 Hz mono `s16le` incremental pipe reader,
/// RAM-only LRU cache (capacity 3), cancellation kill, and source-unchanged check.
use super::model::{Cue, validate_cues};
use crate::{
    file_safety::open_existing_file,
    media::{MediaTool, inspection::{demuxer, inspect_ffprobe}},
};
use std::{
    collections::VecDeque,
    fs,
    io::Read,
    path::Path,
    process::{Command, Stdio},
    sync::{
        LazyLock, Mutex,
        atomic::{AtomicBool, Ordering},
    },
    time::SystemTime,
};

pub const SAMPLE_RATE: i64 = 4_000;
pub const MAX_BINS: usize = 16_000;
const MAX_CACHE: usize = 3;

#[derive(Clone, Debug, PartialEq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Waveform {
    pub duration_ms: i64,
    pub peaks: Vec<f64>,
    pub rms: Vec<f64>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct CacheKey {
    canonical_path: String,
    size: u64,
    modified: Option<SystemTime>,
    bins: usize,
    audio_ordinal: usize,
}

static WAVEFORM_CACHE: LazyLock<Mutex<VecDeque<(CacheKey, Waveform)>>> =
    LazyLock::new(|| Mutex::new(VecDeque::with_capacity(MAX_CACHE)));

pub fn clear_waveform_cache() {
    if let Ok(mut guard) = WAVEFORM_CACHE.lock() {
        guard.clear();
    }
}

/// Pure bucket normalization helper matching `SesDalgaFormu.py::summarize_samples()`.
pub fn summarize_samples(
    samples: &[i16],
    bucket_samples: usize,
    limit_bins: usize,
) -> Result<(Vec<f64>, Vec<f64>), String> {
    if bucket_samples < 1 {
        return Err("Geçersiz özet çözünürlüğü.".to_owned());
    }
    if limit_bins < 1 {
        return Err("Geçersiz özet üst sınırı.".to_owned());
    }
    let mut peaks = Vec::new();
    let mut rms = Vec::new();

    for group in samples.chunks(bucket_samples) {
        if peaks.len() >= limit_bins || group.is_empty() {
            break;
        }
        let max_abs = group
            .iter()
            .map(|&x| (x as i32).abs())
            .max()
            .unwrap_or(0) as f64;
        let sum_sq: f64 = group
            .iter()
            .map(|&x| {
                let v = x as f64;
                v * v
            })
            .sum();
        let peak_val = (max_abs / 32768.0).min(1.0);
        let rms_val = ((sum_sq / (group.len() as f64)).sqrt() / 32768.0).min(1.0);
        peaks.push(peak_val);
        rms.push(rms_val);
    }

    Ok((peaks, rms))
}

fn build_cache_key(video_full: &Path, bins: usize, audio_ordinal: usize) -> Result<CacheKey, String> {
    let meta = fs::symlink_metadata(video_full)
        .map_err(|_| "Video dosyası bulunamadı veya sembolik bağlantı.".to_owned())?;
    if meta.file_type().is_symlink() || !meta.is_file() {
        return Err("Video dosyası bulunamadı veya sembolik bağlantı.".to_owned());
    }
    let canon = fs::canonicalize(video_full)
        .unwrap_or_else(|_| video_full.to_path_buf())
        .to_string_lossy()
        .into_owned();
    Ok(CacheKey {
        canonical_path: canon,
        size: meta.len(),
        modified: meta.modified().ok(),
        bins,
        audio_ordinal,
    })
}

/// Extract bounded mono peak/RMS waveform bins via FFprobe + FFmpeg pipe.
/// Mirrors `SesDalgaFormu.py::extract_waveform()`.
pub fn extract_waveform(
    tool_dir: &Path,
    root: &Path,
    relative: &str,
    max_bins: usize,
    cancel: &AtomicBool,
) -> Result<Waveform, String> {
    extract_waveform_for_audio(tool_dir, root, relative, max_bins, 0, cancel)
}

pub fn extract_waveform_for_audio(
    tool_dir: &Path,
    root: &Path,
    relative: &str,
    max_bins: usize,
    audio_ordinal: usize,
    cancel: &AtomicBool,
) -> Result<Waveform, String> {
    if audio_ordinal >= 128 { return Err("Geçersiz ses izi.".into()); }
    if !(50..=MAX_BINS).contains(&max_bins) {
        return Err("Özet boyutu desteklenmiyor.".to_owned());
    }
    if cancel.load(Ordering::Relaxed) {
        return Err("Dalga formu analizi iptal edildi.".to_owned());
    }

    let _video_lease = open_existing_file(root, relative)
        .map_err(|_| "Video dosyası bulunamadı veya sembolik bağlantı.".to_owned())?;
    let format = demuxer(relative).ok_or_else(|| "Bu medya biçimi desteklenmiyor.".to_owned())?;
    let video_full = root.join(relative);
    let key = build_cache_key(&video_full, max_bins, audio_ordinal)?;

    if let Ok(mut guard) = WAVEFORM_CACHE.lock()
        && let Some(pos) = guard.iter().position(|(k, _)| k == &key)
    {
        let entry = guard.remove(pos).unwrap();
        let result = entry.1.clone();
        guard.push_back(entry);
        return Ok(result);
    }

    let probe_report = inspect_ffprobe(tool_dir, root, relative, cancel)
        .map_err(|_| "Video süresi okunamadı.".to_owned())?;
    let seconds = probe_report
        .raw
        .get("format")
        .and_then(|f| f.get("duration"))
        .and_then(|d| {
            d.as_str()
                .and_then(|s| s.parse::<f64>().ok())
                .or_else(|| d.as_f64())
        })
        .ok_or_else(|| "Video süresi okunamadı.".to_owned())?;
    if !seconds.is_finite() || seconds <= 0.0 || seconds > 1000.0 * 3600.0 {
        return Err("Geçersiz video süresi.".to_owned());
    }
    let duration_ms = (seconds * 1000.0).round_ties_even() as i64;
    let total_samples = (((duration_ms as f64) * (SAMPLE_RATE as f64)) / 1000.0).ceil() as usize;
    let bucket_samples = ((total_samples as f64) / (max_bins as f64))
        .ceil()
        .max(1.0) as usize;

    let ffmpeg_exe = MediaTool::Ffmpeg.layout().1;
    let _ffmpeg_lease = open_existing_file(tool_dir, ffmpeg_exe)
        .map_err(|_| "Dalga formu için FFmpeg ve FFprobe gerekli.".to_owned())?;

    if cancel.load(Ordering::Relaxed) {
        return Err("Dalga formu analizi iptal edildi.".to_owned());
    }

    let mut command = Command::new(tool_dir.join(ffmpeg_exe));
    command
        .current_dir(tool_dir)
        .env_clear()
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    if let Some(system_root) = std::env::var_os("SystemRoot") {
        command.env("SystemRoot", system_root);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    command.args(["-nostdin", "-v", "error", "-protocol_whitelist", "file", "-f", format]);
    if format == "mov" {
        command.args(["-enable_drefs", "0"]);
    }
    command
        .arg("-i")
        .arg(&video_full)
        .arg("-map")
        .arg(format!("0:a:{audio_ordinal}"))
        .arg("-vn")
        .arg("-ac")
        .arg("1")
        .arg("-ar")
        .arg(SAMPLE_RATE.to_string())
        .arg("-f")
        .arg("s16le")
        .arg("pipe:1");

    let mut child = command
        .spawn()
        .map_err(|e| format!("FFmpeg başlatılamadı: {e}"))?;
    let mut stdout = child
        .stdout
        .take()
        .ok_or_else(|| "FFmpeg ses akışı açılamadı.".to_owned())?;

    let mut peaks: Vec<f64> = Vec::new();
    let mut rms: Vec<f64> = Vec::new();
    let mut carry_samples: Vec<i16> = Vec::new();
    let mut byte_carry: Option<u8> = None;
    let mut read_buf = [0u8; 16384];

    let stream_res = (|| -> Result<(), String> {
        loop {
            if cancel.load(Ordering::Relaxed) {
                let _ = child.kill();
                return Err("Dalga formu analizi iptal edildi.".to_owned());
            }
            let n = stdout
                .read(&mut read_buf)
                .map_err(|e| format!("Ses akışı okuma hatası: {e}"))?;
            if n == 0 {
                break;
            }
            let mut slice = &read_buf[..n];
            if let Some(first_byte) = byte_carry.take() {
                carry_samples.push(i16::from_le_bytes([first_byte, slice[0]]));
                slice = &slice[1..];
            }
            let (pairs, rem) = slice.as_chunks::<2>();
            for &[b0, b1] in pairs {
                carry_samples.push(i16::from_le_bytes([b0, b1]));
            }
            if !rem.is_empty() {
                byte_carry = Some(rem[0]);
            }

            let complete = carry_samples.len() / bucket_samples;
            if complete > 0 {
                let consumed = complete * bucket_samples;
                for bucket in carry_samples[..consumed].chunks_exact(bucket_samples) {
                    let max_abs = bucket
                        .iter()
                        .map(|&x| (x as i32).abs())
                        .max()
                        .unwrap_or(0) as f64;
                    let sum_sq: f64 = bucket
                        .iter()
                        .map(|&x| {
                            let v = x as f64;
                            v * v
                        })
                        .sum();
                    peaks.push((max_abs / 32768.0).min(1.0));
                    rms.push(((sum_sq / (bucket.len() as f64)).sqrt() / 32768.0).min(1.0));
                    if peaks.len() > max_bins {
                        let _ = child.kill();
                        return Err(
                            "Video süresi çözümleme sırasında beklenenden fazla çıktı.".to_owned(),
                        );
                    }
                }
                carry_samples.drain(..consumed);
            }
        }
        Ok(())
    })();

    drop(stdout);
    if let Err(err) = stream_res {
        let _ = child.kill();
        let _ = child.wait();
        return Err(err);
    }

    let status = child
        .wait()
        .map_err(|e| format!("FFmpeg tamamlanamadı: {e}"))?;
    if cancel.load(Ordering::Relaxed) {
        return Err("Dalga formu analizi iptal edildi.".to_owned());
    }
    if !status.success() {
        return Err("Video ses akışı çözümlenemedi; ses izi bulunmayabilir.".to_owned());
    }

    if !carry_samples.is_empty() {
        let max_abs = carry_samples
            .iter()
            .map(|&x| (x as i32).abs())
            .max()
            .unwrap_or(0) as f64;
        let sum_sq: f64 = carry_samples
            .iter()
            .map(|&x| {
                let v = x as f64;
                v * v
            })
            .sum();
        peaks.push((max_abs / 32768.0).min(1.0));
        rms.push(((sum_sq / (carry_samples.len() as f64)).sqrt() / 32768.0).min(1.0));
    }

    if peaks.is_empty() {
        return Err("Videoda okunabilir ses verisi yok.".to_owned());
    }
    if build_cache_key(&video_full, max_bins, audio_ordinal)? != key {
        return Err("Video analiz sırasında değişti.".to_owned());
    }

    let wf = Waveform {
        duration_ms,
        peaks,
        rms,
    };
    if let Ok(mut guard) = WAVEFORM_CACHE.lock() {
        if guard.len() >= MAX_CACHE {
            guard.pop_front();
        }
        guard.push_back((key, wf.clone()));
    }
    Ok(wf)
}

/// Return validated candidate cue without mutating the original cue.
/// Mirrors `SesDalgaFormu.py::propose_boundary()`.
pub fn propose_boundary(
    cue: &Cue,
    boundary: &str,
    time_ms: i64,
    duration_ms: i64,
) -> Result<Cue, String> {
    if boundary != "start" && boundary != "end" {
        return Err("Geçersiz işaretçi.".to_owned());
    }
    if duration_ms <= 0 {
        return Err("Video süresi bilinmiyor.".to_owned());
    }
    if !(0..=duration_ms).contains(&time_ms) {
        return Err("İşaretçi video sınırlarının dışında.".to_owned());
    }
    let mut proposed = cue.clone();
    if boundary == "start" {
        proposed.start = time_ms;
    } else {
        proposed.end = time_ms;
    }
    validate_cues(std::slice::from_ref(&proposed))?;
    Ok(proposed)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn summarizes_pcm_samples_and_validates_proposed_boundaries() {
        let samples = [0i16, 16384, -16384, 32767];
        let (peaks, rms) = summarize_samples(&samples, 2, 10).unwrap();
        assert_eq!(peaks.len(), 2);
        assert!((peaks[0] - 0.5).abs() < 1e-6);
        assert!((peaks[1] - (32767.0 / 32768.0)).abs() < 1e-6);
        assert!(rms[1] > rms[0]);

        let cue = Cue {
            start: 1000,
            end: 3000,
            text: "Test".into(),
        };
        let moved = propose_boundary(&cue, "start", 1200, 5000).unwrap();
        assert_eq!(moved.start, 1200);
        assert!(propose_boundary(&cue, "start", 3500, 5000).is_err());
        assert!(propose_boundary(&cue, "end", 6000, 5000).is_err());
    }
}
