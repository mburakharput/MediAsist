//! FFmpeg input for the legacy 100 Hz subtitle synchronization model.
use crate::{
    file_safety::open_existing_file,
    media::{MediaTool, ToolProcessError, inspection::{demuxer, inspect_ffprobe}, process},
};
use regex::Regex;
use serde_json::Value;
use std::{io::{self, Read}, path::Path, process::Command, sync::{LazyLock, atomic::{AtomicBool, Ordering}}, time::Duration};

const SAMPLE_RATE: usize = 16_000;
const FRAME_SAMPLES: usize = SAMPLE_RATE * 30 / 1000;
const MAX_FRAMES: usize = 8 * 3600 * 1000 / 30;

#[derive(Debug, PartialEq, Eq)]
pub struct SpeechActivity {
    pub frames: Vec<u8>,
    pub stream_index: u64,
    pub language: Option<String>,
}

fn flag(stream: &Value, name: &str) -> bool {
    stream["disposition"][name].as_u64().is_some_and(|value| value != 0)
}

fn choose_stream(report: &Value) -> Result<(u64, Option<String>), String> {
    static NON_DIALOGUE: LazyLock<Regex> = LazyLock::new(|| {
        Regex::new(r"(?i)commentary|director|yorum|audio.?description|sesli betim").expect("static regex")
    });
    let streams = report["streams"].as_array().ok_or("Ses kanalları okunamadı.")?;
    let mut eligible = streams.iter().filter(|stream| {
        stream["codec_type"].as_str() == Some("audio")
            && stream["index"].as_u64().is_some()
            && !flag(stream, "comment")
            && !flag(stream, "visual_impaired")
            && !NON_DIALOGUE.is_match(stream["tags"]["title"].as_str().unwrap_or_default())
    });
    let first = eligible.next().ok_or("Uygun konuşma ses kanalı bulunamadı.")?;
    let selected = if flag(first, "default") { first } else {
        eligible.find(|stream| flag(stream, "default")).unwrap_or(first)
    };
    Ok((selected["index"].as_u64().expect("eligible stream index"),
        selected["tags"]["language"].as_str().map(str::to_owned)))
}

fn classify_pcm(
    mut stream: impl Read,
    mut classify: impl FnMut(&[i16]) -> Result<bool, String>,
    exceeded: &AtomicBool,
) -> Result<Vec<u8>, ToolProcessError> {
    let mut frame = [0u8; FRAME_SAMPLES * 2];
    let mut samples = [0i16; FRAME_SAMPLES];
    let mut output = Vec::new();
    loop {
        match stream.read_exact(&mut frame) {
            Err(error) if error.kind() == io::ErrorKind::UnexpectedEof => break,
            Err(error) => return Err(ToolProcessError::Io(error)),
            Ok(()) => {}
        }
        if output.len() / 3 == MAX_FRAMES {
            exceeded.store(true, Ordering::Release);
            return Err(ToolProcessError::OutputLimit);
        }
        for (sample, &[low, high]) in samples.iter_mut().zip(frame.as_chunks::<2>().0) {
            *sample = i16::from_le_bytes([low, high]);
        }
        let active = classify(&samples).map_err(|message| ToolProcessError::Io(io::Error::other(message)))?;
        output.extend_from_slice(&[u8::from(active); 3]);
    }
    if output.is_empty() {
        return Err(ToolProcessError::Io(io::Error::other("Ses boş veya çözülemedi.")));
    }
    Ok(output)
}

/// Decodes one approved local input and feeds complete 30 ms samples to a
/// caller-provided classifier. A video and its parent directory stay open.
pub fn extract_speech_activity(
    tool_dir: &Path,
    root: &Path,
    relative: &str,
    cancel: &AtomicBool,
    classify: impl FnMut(&[i16]) -> Result<bool, String> + Send + 'static,
) -> Result<SpeechActivity, String> {
    let format = demuxer(relative).ok_or("Bu medya biçimi desteklenmiyor.")?;
    let _source = open_existing_file(root, relative).map_err(|_| "Kaynak medya dosyası açılamadı.")?;
    let report = inspect_ffprobe(tool_dir, root, relative, cancel)
        .map_err(|error| format!("Medya bilgisi okunamadı: {error:?}"))?;
    let (stream_index, language) = choose_stream(&report.raw)?;
    let duration = &report.raw["format"]["duration"];
    let seconds = duration.as_f64().or_else(|| duration.as_str()?.parse::<f64>().ok());
    if !seconds.is_some_and(|seconds| seconds > 0.0 && seconds <= 8.0 * 3600.0) {
        return Err("Video süresi belirlenemedi veya 8 saat sınırını aşıyor.".into());
    }
    let executable = MediaTool::Ffmpeg.layout().1;
    let _ffmpeg = open_existing_file(tool_dir, executable).map_err(|_| "FFmpeg bulunamadı.")?;
    let mut command = Command::new(tool_dir.join(executable));
    command.current_dir(tool_dir).env_clear();
    if let Some(system_root) = std::env::var_os("SystemRoot") {
        command.env("SystemRoot", system_root);
    }
    command.args(["-nostdin", "-v", "error", "-protocol_whitelist", "file", "-f", format]);
    if format == "mov" {
        command.args(["-enable_drefs", "0"]);
    }
    command.arg("-i").arg(root.join(relative)).arg("-map").arg(format!("0:{stream_index}"))
        .args(["-vn", "-sn", "-dn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"]);
    let (frames, _) = process::run_with_stdout(command, Duration::from_secs(7200), 64 * 1024, cancel,
        move |stdout, exceeded| classify_pcm(stdout, classify, exceeded))
        .map_err(|error| format!("Konuşma etkinliği okunamadı: {error:?}"))?;
    Ok(SpeechActivity { frames, stream_index, language })
}

/// Pure-Rust 16 kHz / 30 ms speech-band (250–3600 Hz) voice activity detector
/// with adaptive noise-floor tracking and hangover smoothing.
pub fn speech_band_vad_classifier() -> impl FnMut(&[i16]) -> Result<bool, String> + Send + 'static {
    let mut hp_prev_x = 0.0_f64;
    let mut hp_prev_y = 0.0_f64;
    let mut lp_prev_y = 0.0_f64;
    let mut noise_floor = 0.004_f64;
    let mut hangover = 0_u8;
    // 1st-order high-pass (~250 Hz at 16 kHz) & low-pass (~3600 Hz at 16 kHz)
    let hp_alpha = 0.906_f64;
    let lp_alpha = 0.586_f64;

    move |samples: &[i16]| -> Result<bool, String> {
        if samples.is_empty() {
            return Ok(false);
        }
        let mut energy_sum = 0.0_f64;
        let mut band_sum = 0.0_f64;
        let mut zcr = 0_usize;
        let mut prev_sign = false;
        for (idx, &raw) in samples.iter().enumerate() {
            let x = f64::from(raw) / 32768.0;
            energy_sum += x * x;
            let hp = hp_alpha * (hp_prev_y + x - hp_prev_x);
            hp_prev_x = x;
            hp_prev_y = hp;
            let bp = lp_prev_y + lp_alpha * (hp - lp_prev_y);
            lp_prev_y = bp;
            band_sum += bp * bp;
            let sign = bp >= 0.0;
            if idx > 0 && sign != prev_sign {
                zcr += 1;
            }
            prev_sign = sign;
        }
        let n = samples.len() as f64;
        let full_rms = (energy_sum / n).sqrt();
        let band_rms = (band_sum / n).sqrt();
        let zcr_rate = zcr as f64 / n;

        if band_rms < noise_floor * 1.6 {
            noise_floor = (0.985 * noise_floor + 0.015 * band_rms).clamp(0.0008, 0.05);
        } else {
            noise_floor = (0.998 * noise_floor + 0.002 * band_rms).clamp(0.0008, 0.05);
        }

        let snr_ok = band_rms > (noise_floor * 2.6).max(0.006);
        let band_ratio_ok = full_rms <= 1e-6 || (band_rms / full_rms) >= 0.32;
        let zcr_ok = (0.015..=0.45).contains(&zcr_rate);
        let speech_now = snr_ok && band_ratio_ok && zcr_ok;

        if speech_now {
            hangover = 2;
            Ok(true)
        } else if hangover > 0 && band_rms > (noise_floor * 1.4).max(0.003) {
            hangover -= 1;
            Ok(true)
        } else {
            hangover = 0;
            Ok(false)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::subtitle::{Cue, auto_sync::{Alignment, assess}};

    #[test]
    fn defaults_to_dialogue_and_filters_commentary_and_audio_description() {
        let report = serde_json::json!({"streams": [
            {"codec_type":"video", "index":0},
            {"codec_type":"audio", "index":1, "disposition":{"default":1,"comment":1}},
            {"codec_type":"audio", "index":2, "disposition":{"visual_impaired":1}},
            {"codec_type":"audio", "index":3, "tags":{"title":"Director Commentary"}},
            {"codec_type":"audio", "index":4, "tags":{"language":"eng"}},
            {"codec_type":"audio", "index":5, "disposition":{"default":1}, "tags":{"language":"tur"}}
        ]});
        assert_eq!(choose_stream(&report).unwrap(), (5, Some("tur".into())));
    }

    #[test]
    fn classifies_complete_30ms_frames_and_drops_partial_tail() {
        let pcm: Vec<u8> = (0..FRAME_SAMPLES * 2 + 20).flat_map(|index| {
            let sample: i16 = if index < FRAME_SAMPLES { -20 } else { 100 };
            sample.to_le_bytes()
        }).collect();
        let flags = classify_pcm(pcm.as_slice(), |frame| {
            assert_eq!(frame.len(), 480);
            Ok(frame[0] > 0)
        }, &AtomicBool::new(false)).unwrap();
        assert_eq!(flags, [0, 0, 0, 1, 1, 1]);
    }

    #[test]
    fn speech_band_vad_recovers_shifted_subtitle_offset_with_auto_sync() {
        let mut true_cues = Vec::new();
        let mut cursor_ms = 6_000_i64;
        for idx in 0..90_i64 {
            let gap = 1_600 + ((idx * 173) % 3_100);
            let dur = 1_100 + ((idx * 97) % 1_500);
            cursor_ms += gap;
            true_cues.push(Cue {
                start: cursor_ms,
                end: cursor_ms + dur,
                text: format!("Satır {}", idx + 1),
            });
            cursor_ms += dur;
        }
        let total_ms = (cursor_ms + 10_000) as usize;
        let total_samples = total_ms * (SAMPLE_RATE / 1000);
        let mut pcm = vec![0u8; total_samples * 2];

        // Fill low ambient background hiss + synthesize 440 Hz + 880 Hz dialogue bursts at true_cues
        let mut lfsr = 0xACE1_u32;
        for i in 0..total_samples {
            lfsr = (lfsr >> 1) ^ (-(lfsr as i32 & 1) as u32 & 0xB400);
            let noise = ((lfsr & 0xFF) as i16 - 128) * 2;
            pcm[i * 2..i * 2 + 2].copy_from_slice(&noise.to_le_bytes());
        }
        for cue in &true_cues {
            let s0 = (cue.start as usize) * 16;
            let s1 = ((cue.end as usize) * 16).min(total_samples);
            for i in s0..s1 {
                let t = i as f64 / SAMPLE_RATE as f64;
                let voice = ((std::f64::consts::TAU * 420.0 * t).sin() * 7500.0
                    + (std::f64::consts::TAU * 980.0 * t).sin() * 4200.0) as i16;
                pcm[i * 2..i * 2 + 2].copy_from_slice(&voice.to_le_bytes());
            }
        }

        let mask = classify_pcm(
            pcm.as_slice(),
            speech_band_vad_classifier(),
            &AtomicBool::new(false),
        )
        .expect("VAD classifies synthetic PCM");

        let shifted_cues: Vec<Cue> = true_cues
            .iter()
            .map(|c| Cue {
                start: c.start + 4500,
                end: c.end + 4500,
                text: c.text.clone(),
            })
            .collect();

        let result = assess(&shifted_cues, &mask, &AtomicBool::new(false)).expect("assess succeeds");
        let Alignment::Proposal { scale, offset_ms, .. } = result else {
            panic!("expected Proposal, got {result:?}");
        };
        assert!((scale - 1.0).abs() < 1e-9);
        assert!(
            (offset_ms - (-4500)).abs() <= 120,
            "expected ~ -4500 ms offset recovery, got {offset_ms} ms"
        );
    }
}
