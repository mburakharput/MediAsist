//! Opt-in Python-vs-Rust kıyas ölçümleri.
//!
//! Çalıştırma (aynı fixture dosyalarını Python betiği de kullanır):
//! `MEDIASIST_BENCH_SRT=<10k.srt> MEDIASIST_BENCH_ARCHIVE=<klasör>
//!  cargo test --release --lib --locked benchmarks:: -- --ignored --nocapture`
//!
//! Ölçüm sonuçları yalnız konsola yazılır; üretim ekranlarına hiçbir veri aktarılmaz.

#[cfg(test)]
mod tests {
    use std::path::PathBuf;
    use std::sync::atomic::AtomicBool;
    use std::time::Instant;

    use crate::subtitle::model::{diagnose_issues, read_srt};
    use crate::subtitle::transforms::line_wrap;

    fn env_path(name: &str) -> Option<PathBuf> {
        std::env::var_os(name).map(PathBuf::from).filter(|p| p.exists())
    }

    #[test]
    #[ignore = "kıyas: MEDIASIST_BENCH_SRT ve MEDIASIST_BENCH_ARCHIVE gerekir"]
    fn python_parity_benchmark_10k_subtitle_and_archive_sha256() {
        let mut report = serde_json::Map::new();

        if let Some(srt) = env_path("MEDIASIST_BENCH_SRT") {
            // Bir ısınma turu, ardından 5 ölçümün medyanı.
            let mut parse = Vec::new();
            let mut issues = Vec::new();
            let mut wrap = Vec::new();
            let mut cue_count = 0usize;
            let mut issue_rows = 0usize;
            for round in 0..6 {
                let t0 = Instant::now();
                let (_raw, cues, _enc) = read_srt(&srt).expect("10k SRT okunmalı");
                let p = t0.elapsed().as_secs_f64() * 1000.0;
                let t1 = Instant::now();
                let found = diagnose_issues(&cues);
                let i = t1.elapsed().as_secs_f64() * 1000.0;
                let t2 = Instant::now();
                let wrapped = line_wrap(&cues, 42, None).expect("satır sarma");
                let w = t2.elapsed().as_secs_f64() * 1000.0;
                assert_eq!(wrapped.len(), cues.len());
                cue_count = cues.len();
                issue_rows = found.len();
                if round > 0 {
                    parse.push(p);
                    issues.push(i);
                    wrap.push(w);
                }
            }
            let median = |v: &mut Vec<f64>| {
                v.sort_by(|a, b| a.partial_cmp(b).unwrap());
                (v[v.len() / 2] * 100.0).round() / 100.0
            };
            let (pm, im, wm) = (median(&mut parse), median(&mut issues), median(&mut wrap));
            report.insert(
                "rust10kSubtitle".into(),
                serde_json::json!({
                    "cues": cue_count,
                    "parseMs": pm,
                    "issuesMs": im,
                    "lineWrapMs": wm,
                    "totalMs": ((pm + im + wm) * 100.0).round() / 100.0,
                    "issueRows": issue_rows,
                }),
            );
        }

        if let Some(folder) = env_path("MEDIASIST_BENCH_ARCHIVE") {
            let cancel = AtomicBool::new(false);
            let t0 = Instant::now();
            let snap = crate::archive::snapshot(&folder, &cancel).expect("arşiv anlık görüntüsü");
            let ms = t0.elapsed().as_secs_f64() * 1000.0;
            report.insert(
                "rustArchiveSha256".into(),
                serde_json::json!({
                    "files": snap.records.len(),
                    "ms": (ms * 100.0).round() / 100.0,
                }),
            );
        }

        println!("BENCH_JSON={}", serde_json::Value::Object(report));
    }
}
