/// Stage 7 & Stage 8 – Subtitle model, format parsers, exports, pure transforms,
/// Studio timeline/history/dual-save, temporal comparison, preflight sync checks,
/// episode pairing, season audit, FFmpeg waveform summary, and Turkish review oracle.
pub mod auto_sync;
#[cfg(windows)]
pub mod speech_activity;
pub mod compare;
pub mod encoding;
pub mod export;
pub mod model;
#[cfg(all(test, windows))]
pub mod oracle;
pub mod pairing;
pub mod studio;
pub mod sub;
pub mod transforms;
pub mod turkish_dictionary;
pub mod waveform;
#[cfg(windows)]
pub mod translation;
#[cfg(windows)]
pub mod word_com;

pub use compare::{
    OffsetSuggestion, QualityFinding, ReviewRecord, SpeechGapCandidate, SubtitleMatch,
    TimebaseWarning, TranslationCandidate, check_sorted_cues, compare_subtitles,
    detect_constant_offset, detect_timebase_warnings, find_missing_translation_candidates,
    mark_candidates_uncertain, merge_review_records, quality_findings,
};
pub use encoding::{
    SrtEncoding, convert_encoding, decode, decode_cp1254, encode_cp1254, encode_with_encoding,
    remove_empty_blocks,
};
pub use export::{
    AssExportOptions, ass_color, ass_text, ass_timestamp, export_subtitle_copy, render_ass,
    render_export_bytes,
};
pub use model::{
    Cue, LoadedSrt, MAX_TIME_MS, cue_cps, diagnose_issues, format_stamp, parse_millis,
    parse_srt_bytes, parse_srt_bytes_lenient, read_srt, render_srt_text, save_srt_in_place,
    save_srt_versioned, srt_bytes_utf8_bom, validate_cues,
};
#[cfg(all(test, windows))]
pub use oracle::{
    TurkishProposalDto, TurkishReviewReport, inspect_turkish_review_with_oracle,
};
pub use pairing::{
    ArchiveAuditFinding, ArchiveSubtitleAudit, PairingRow, SEASON_SCHEMA, analyze_season,
    audit_subtitle_archive, episode_tuple, normalized_series_title, plan_subtitle_pairing,
    season_language, season_report_csv, season_report_json, selected_suffix, suffix_tags,
};
pub use studio::{
    CueTimeline, DualEditorSaveColumn, DualEditorSavedOutcome, EditorSnapshot, LocalEndpoint,
    StudioHistory, reading_time, save_dual_editors, suggest_overlap_fixes, validate_proposal,
};
pub use sub::{RationalFps, SubParseError, SubParseInfo, create_sub_working_copy, parse_sub};
pub use transforms::{
    CueDiffRow, affine_cues, cue_differences, fps_convert, insert_cue, line_wrap, lower_tr,
    replace_text, two_points_sync, upper_tr,
};
pub use turkish_dictionary::{
    NativeTurkishProposal, NativeTurkishReviewReport, apply_accepted_turkish_proposals,
    inspect_cues_turkish_dictionary, native_ruleset_id,
};
pub use waveform::{
    Waveform, clear_waveform_cache, extract_waveform, propose_boundary, summarize_samples,
};

#[cfg(test)]
mod differential_tests {
    use super::*;
    use std::{fs, path::PathBuf, process::Command, sync::atomic::AtomicBool};

    #[test]
    #[ignore = "requires MEDIASIST_TEST_PYTHON and the local Python source tree"]
    fn python_and_rust_subtitle_engines_produce_identical_outputs() {
        let python = std::env::var_os("MEDIASIST_TEST_PYTHON").expect("set MEDIASIST_TEST_PYTHON");
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let uygulama_dir = manifest_dir
            .parent()
            .and_then(|p| p.parent())
            .expect("workspace root")
            .join("uygulama");

        let tmp = std::env::temp_dir().join(format!(
            "mediasist_sub_diff_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&tmp).unwrap();

        let srt_cp1254_text = "1\r\n00:00:01,250 --> 00:00:03,500\r\n{\\an8}<i>Merhaba</i> <font color=\"#ff00aa\" size=\"36\">İstanbul</font>\r\n\r\n\
                               2\r\n00:00:04,000 --> 00:00:06,200\r\nBu satır biçim etiketi içermez ve kırk iki karakter sınırına göre sarılacaktır.\r\n";
        let srt_bytes = encode_cp1254(srt_cp1254_text).unwrap();
        let srt_path = tmp.join("test_cp1254.srt");
        fs::write(&srt_path, &srt_bytes).unwrap();

        let micro_path = tmp.join("micro.sub");
        fs::write(&micro_path, "{0}{0}23.976\r\n{24}{72}{y:ib}Birinci|İkinci\r\n").unwrap();

        let mpl2_path = tmp.join("mpl2.sub");
        fs::write(&mpl2_path, "[12][35]/Eğik yazı|Düz yazı\r\n").unwrap();

        let sv_path = tmp.join("subviewer.sub");
        fs::write(
            &sv_path,
            "[INFORMATION]\n[SUBTITLE]\n00:00:02.05,00:00:04.50\nSatır 1[br]Satır 2\n\n",
        )
        .unwrap();

        let py_script = r##"
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import AltyaziMotoru, SrtBicimi, SubMetin, AltyaziAraclari, AltyaziDisAktar, AltyaziBicimIslemleri

folder = Path(sys.argv[2])
raw, cues = AltyaziMotoru.read_srt(folder / "test_cp1254.srt")
_, enc = SrtBicimi.decode(raw)
iss = {str(k): v for k, v in AltyaziMotoru.issues(cues).items()}

wrapped = AltyaziAraclari.line_wrap(cues, width=38)
replaced = AltyaziAraclari.replace_text(cues, "İstanbul", "Ankara", case_sensitive=True)
synced = AltyaziAraclari.two_points(cues, 1250, 1500, 4000, 4500)
fps_conv = AltyaziAraclari.fps_convert(cues, "25", "24000/1001")
inserted = AltyaziAraclari.insert_text(cues, 7000, 8500, "Ek satır", gap_ms=200)

m_cues, m_info = SubMetin.parse_sub(folder / "micro.sub")
mpl_cues, mpl_info = SubMetin.parse_sub(folder / "mpl2.sub")
sv_cues, sv_info = SubMetin.parse_sub(folder / "subviewer.sub")

vtt_hex = AltyaziDisAktar.render(cues, ".vtt").hex()
ass_hex = AltyaziDisAktar.render(cues, ".ass", {"font": "Arial", "size": 48, "color": "#ffff00", "border_color": "#000000", "outline": 2, "shadow": 1, "rotation": 0, "fade_in": 100, "fade_out": 150, "alignment": 2, "placement": "fixed", "x": 960, "y": 980, "width": 1920, "height": 1080}, {0, 1}).hex()
srt_export_hex = AltyaziDisAktar.render(cues, ".srt").hex()

print(json.dumps({
    "encoding": enc,
    "cues": cues,
    "issues": iss,
    "wrapped": wrapped,
    "replaced": replaced,
    "synced": synced,
    "fps_conv": fps_conv,
    "inserted": inserted,
    "micro": {"cues": m_cues, "fps": m_info["fps"], "format": m_info["format"]},
    "mpl2": {"cues": mpl_cues, "format": mpl_info["format"]},
    "subviewer": {"cues": sv_cues, "format": sv_info["format"]},
    "vtt_hex": vtt_hex,
    "ass_hex": ass_hex,
    "srt_export_hex": srt_export_hex,
    "upper_tr": AltyaziBicimIslemleri.upper_tr("istanbul ışık"),
    "lower_tr": AltyaziBicimIslemleri.lower_tr("İSTANBUL IŞIK"),
}))
"##;

        let out = Command::new(python)
            .args(["-c", py_script])
            .arg(&uygulama_dir)
            .arg(&tmp)
            .env("PYTHONUTF8", "1")
            .output()
            .expect("run python subtitle oracle");
        assert!(
            out.status.success(),
            "python stderr: {}",
            String::from_utf8_lossy(&out.stderr)
        );

        let oracle: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();

        let (_r_raw, r_cues, r_enc) = read_srt(&srt_path).unwrap();
        assert_eq!(r_enc.label(), oracle["encoding"].as_str().unwrap());
        assert_eq!(serde_json::to_value(&r_cues).unwrap(), oracle["cues"]);

        let r_issues: serde_json::Map<String, serde_json::Value> = diagnose_issues(&r_cues)
            .into_iter()
            .map(|(k, v)| (k.to_string(), serde_json::to_value(v).unwrap()))
            .collect();
        assert_eq!(serde_json::Value::Object(r_issues), oracle["issues"]);

        assert_eq!(
            serde_json::to_value(line_wrap(&r_cues, 38, None).unwrap()).unwrap(),
            oracle["wrapped"]
        );
        assert_eq!(
            serde_json::to_value(
                replace_text(&r_cues, "İstanbul", "Ankara", true, false, None).unwrap()
            )
            .unwrap(),
            oracle["replaced"]
        );
        assert_eq!(
            serde_json::to_value(two_points_sync(&r_cues, 1250, 1500, 4000, 4500).unwrap())
                .unwrap(),
            oracle["synced"]
        );
        assert_eq!(
            serde_json::to_value(fps_convert(&r_cues, "25", "24000/1001").unwrap()).unwrap(),
            oracle["fps_conv"]
        );
        assert_eq!(
            serde_json::to_value(insert_cue(&r_cues, 7000, 8500, "Ek satır", 200).unwrap())
                .unwrap(),
            oracle["inserted"]
        );

        let (m_cues, m_info) = parse_sub(&micro_path, None).unwrap();
        assert_eq!(serde_json::to_value(&m_cues).unwrap(), oracle["micro"]["cues"]);
        assert_eq!(m_info.fps.as_deref(), oracle["micro"]["fps"].as_str());
        assert_eq!(m_info.format, oracle["micro"]["format"].as_str().unwrap());

        let (mpl_cues, mpl_info) = parse_sub(&mpl2_path, None).unwrap();
        assert_eq!(serde_json::to_value(&mpl_cues).unwrap(), oracle["mpl2"]["cues"]);
        assert_eq!(mpl_info.format, oracle["mpl2"]["format"].as_str().unwrap());

        let (sv_cues, sv_info) = parse_sub(&sv_path, None).unwrap();
        assert_eq!(
            serde_json::to_value(&sv_cues).unwrap(),
            oracle["subviewer"]["cues"]
        );
        assert_eq!(sv_info.format, oracle["subviewer"]["format"].as_str().unwrap());

        let hex_of = |bytes: &[u8]| -> String {
            bytes.iter().map(|b| format!("{b:02x}")).collect()
        };
        let r_vtt = render_export_bytes(&r_cues, ".vtt", None, None).unwrap();
        assert_eq!(hex_of(&r_vtt), oracle["vtt_hex"].as_str().unwrap());

        let r_srt_exp = render_export_bytes(&r_cues, ".srt", None, None).unwrap();
        assert_eq!(hex_of(&r_srt_exp), oracle["srt_export_hex"].as_str().unwrap());

        let ass_opts = AssExportOptions {
            width: Some(1920),
            height: Some(1080),
            font: Some("Arial".into()),
            size: Some(48.0),
            outline: Some(2.0),
            shadow: Some(1.0),
            rotation: Some(0.0),
            fade_in: Some(100),
            fade_out: Some(150),
            alignment: Some(2),
            color: Some("#ffff00".into()),
            border_color: Some("#000000".into()),
            placement: Some("fixed".into()),
            x: Some(960),
            y: Some(980),
            x2: Some(0),
            y2: Some(0),
        };
        let r_ass = render_export_bytes(&r_cues, ".ass", Some(&ass_opts), Some(&[0, 1])).unwrap();
        assert_eq!(hex_of(&r_ass), oracle["ass_hex"].as_str().unwrap());

        assert_eq!(upper_tr("istanbul ışık"), oracle["upper_tr"].as_str().unwrap());
        assert_eq!(lower_tr("İSTANBUL IŞIK"), oracle["lower_tr"].as_str().unwrap());

        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    #[ignore = "requires MEDIASIST_TEST_PYTHON and the local Python source tree"]
    fn stage8_python_and_rust_editing_compare_pairing_season_and_waveform_match() {
        let python = std::env::var_os("MEDIASIST_TEST_PYTHON").expect("set MEDIASIST_TEST_PYTHON");
        let python_path = PathBuf::from(&python);
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let uygulama_dir = manifest_dir
            .parent()
            .and_then(|p| p.parent())
            .expect("workspace root")
            .join("uygulama");

        let tmp = std::env::temp_dir().join(format!(
            "mediasist_stage8_diff_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let season_dir = tmp.join("Sezon1");
        fs::create_dir_all(&season_dir).unwrap();

        let vid1 = season_dir.join("Deneme.Dizi.S01E01.1080p.mkv");
        let tr1 = season_dir.join("Deneme.Dizi.S01E01.tr.srt");
        let en1 = season_dir.join("Deneme.Dizi.S01E01.en.srt");
        fs::write(&vid1, b"fakevideo").unwrap();
        fs::write(
            &tr1,
            "1\r\n00:00:01,000 --> 00:00:02,200\r\npekala hala buradayız.\r\n\r\n\
             2\r\n00:00:02,100 --> 00:00:03,800\r\n<i>İkinci satır\r\n\r\n\
             3\r\n00:00:05,000 --> 00:00:06,500\r\nÜçüncü satır.\r\n\r\n\
             4\r\n00:00:08,000 --> 00:00:09,500\r\nDördüncü satır.\r\n",
        )
        .unwrap();
        fs::write(
            &en1,
            "1\r\n00:00:01,000 --> 00:00:02,200\r\nAll right we are still here.\r\n\r\n\
             2\r\n00:00:02,100 --> 00:00:03,800\r\nSecond line.\r\n\r\n\
             3\r\n00:00:05,000 --> 00:00:06,500\r\nThird line.\r\n\r\n\
             4\r\n00:00:08,000 --> 00:00:09,500\r\nFourth line.\r\n\r\n\
             5\r\n00:00:12,000 --> 00:00:14,000\r\nFifth untranslated line.\r\n",
        )
        .unwrap();

        let py_script = r#"
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import AltyaziMotoru, AltyaziZamanIndeksi, AltyaziCakisma, AltyaziKarsilastirma
import EksikCeviriAnalizi, SenkronizasyonOnKontrol, KurguFpsOnKontrol
import AltyaziKaliteRaporu, OrtakInceleme, SezonAltyaziDenetimi, SesDalgaFormu

season_dir = Path(sys.argv[2])
_, tr_cues = AltyaziMotoru.read_srt(season_dir / "Deneme.Dizi.S01E01.tr.srt")
_, en_cues = AltyaziMotoru.read_srt(season_dir / "Deneme.Dizi.S01E01.en.srt")

tl = AltyaziZamanIndeksi.CueTimeline(tr_cues)
active_at = [idx for idx, _ in tl.active(2150)]
ov_after, ov_rem = AltyaziCakisma.suggest(tr_cues)

matches = AltyaziKarsilastirma.karsilastir(en_cues, tr_cues, manuel_noktalar=[(0, 0)])
cands = EksikCeviriAnalizi.adaylari_bul(matches)
kalite = AltyaziKaliteRaporu.kalite_bulgulari(tr_cues)
merged = OrtakInceleme.birlestir(cands, [{"baslangic_ms": 12100, "bitis_ms": 13900}], kalite=kalite)

shifted = [{"start": c["start"] + 2000, "end": c["end"] + 2000, "text": c["text"]} for c in tr_cues]
off = SenkronizasyonOnKontrol.olasi_sabit_kayma(en_cues, shifted)

fps_src = [{"start": i * 2000 + 1000, "end": i * 2000 + 2200, "text": f"L{i}"} for i in range(10)]
fps_dst = [{"start": round(c["start"] * 24 / 25), "end": round(c["end"] * 24 / 25), "text": c["text"]} for c in fps_src]
tb_warn = KurguFpsOnKontrol.zaman_tabani_uyarilari(fps_src, fps_dst)

season_rep = SezonAltyaziDenetimi.analyze_season(season_dir)
season_csv = SezonAltyaziDenetimi.report_csv(season_rep)
wf_peaks, wf_rms = SesDalgaFormu.summarize_samples([0, 8192, -16384, 32767, -32768, 4096], bucket_samples=2)

print(json.dumps({
    "active_at": active_at,
    "ov_after": ov_after,
    "ov_rem": [list(x) for x in ov_rem],
    "matches": [m.as_dict() for m in matches],
    "cands": [c.as_dict() for c in cands],
    "kalite": [{"tur": k.tur, "baslangicMs": k.baslangic_ms, "bitisMs": k.bitis_ms, "aciklama": k.aciklama, "hedefSatirlari": list(k.hedef_satirlari), "onem": k.onem} for k in kalite],
    "merged_count": len(merged),
    "merged_linked": sum(1 for r in merged if r.baglantili),
    "offset": {"kaymaMs": off.kayma_ms, "baslangictaEslesen": off.baslangicta_eslesen, "onerilenEslesen": off.onerilen_eslesen} if off else None,
    "tb_tur": [w.tur for w in tb_warn],
    "season_summary": season_rep["summary"],
    "season_csv": season_csv,
    "wf_peaks": list(wf_peaks),
    "wf_rms": list(wf_rms),
}, ensure_ascii=False))
"#;

        let out = Command::new(&python_path)
            .args(["-c", py_script])
            .arg(&uygulama_dir)
            .arg(&season_dir)
            .env("PYTHONUTF8", "1")
            .output()
            .expect("run stage 8 python oracle");
        assert!(
            out.status.success(),
            "python stderr: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        let oracle: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();

        let (_, r_tr, _) = read_srt(&tr1).unwrap();
        let (_, r_en, _) = read_srt(&en1).unwrap();

        // 1. CueTimeline
        let tl = CueTimeline::new(&r_tr);
        let active_ix: Vec<usize> = tl.active(2150).into_iter().map(|(i, _)| i).collect();
        assert_eq!(serde_json::to_value(active_ix).unwrap(), oracle["active_at"]);

        // 2. Overlap fixes
        let (ov_after, ov_rem) = suggest_overlap_fixes(&r_tr, 10, 300).unwrap();
        assert_eq!(serde_json::to_value(&ov_after).unwrap(), oracle["ov_after"]);
        let ov_rem_vec: Vec<Vec<usize>> = ov_rem.into_iter().map(|(a, b)| vec![a, b]).collect();
        assert_eq!(serde_json::to_value(ov_rem_vec).unwrap(), oracle["ov_rem"]);

        // 3. Compare + anchors + missing translation candidates + quality + shared review merge
        let r_matches = compare_subtitles(&r_en, &r_tr, 0, 1.0, 0.35, 4, &[(0, 0)]).unwrap();
        let r_matches_dicts: Vec<_> = r_matches.iter().map(|m| m.to_python_dict()).collect();
        assert_eq!(serde_json::to_value(r_matches_dicts).unwrap(), oracle["matches"]);

        let r_cands = find_missing_translation_candidates(&r_matches, 500, true).unwrap();
        let r_cands_dicts: Vec<_> = r_cands.iter().map(|c| c.to_python_dict()).collect();
        assert_eq!(serde_json::to_value(r_cands_dicts).unwrap(), oracle["cands"]);

        let r_kalite = quality_findings(&r_tr).unwrap();
        assert_eq!(serde_json::to_value(&r_kalite).unwrap(), oracle["kalite"]);

        let r_merged = merge_review_records(
            &r_cands,
            &[SpeechGapCandidate {
                baslangic_ms: 12100,
                bitis_ms: 13900,
                aciklama: None,
                riskler: Vec::new(),
                inceleme_durumu: None,
            }],
            &r_kalite,
            &[],
            500,
        )
        .unwrap();
        assert_eq!(r_merged.len(), oracle["merged_count"].as_u64().unwrap() as usize);
        assert_eq!(
            r_merged.iter().filter(|r| r.baglantili).count(),
            oracle["merged_linked"].as_u64().unwrap() as usize
        );

        // 4. Constant-offset & FPS preflight warnings
        let shifted: Vec<Cue> = r_tr
            .iter()
            .map(|c| Cue {
                start: c.start + 2000,
                end: c.end + 2000,
                text: c.text.clone(),
            })
            .collect();
        let r_off = detect_constant_offset(&r_en, &shifted, 1.0, 0)
            .unwrap()
            .unwrap();
        assert_eq!(r_off.kayma_ms, oracle["offset"]["kaymaMs"].as_i64().unwrap());
        assert_eq!(
            r_off.onerilen_eslesen,
            oracle["offset"]["onerilenEslesen"].as_u64().unwrap() as usize
        );

        let fps_src: Vec<Cue> = (0..10)
            .map(|i| Cue {
                start: i * 2000 + 1000,
                end: i * 2000 + 2200,
                text: format!("L{i}"),
            })
            .collect();
        let fps_dst: Vec<Cue> = fps_src
            .iter()
            .map(|c| Cue {
                start: ((c.start as f64) * 24.0 / 25.0).round_ties_even() as i64,
                end: ((c.end as f64) * 24.0 / 25.0).round_ties_even() as i64,
                text: c.text.clone(),
            })
            .collect();
        let r_tb = detect_timebase_warnings(&fps_src, &fps_dst, 1.0, 0).unwrap();
        let r_tb_tur: Vec<&str> = r_tb.iter().map(|w| w.tur.as_str()).collect();
        assert_eq!(serde_json::to_value(r_tb_tur).unwrap(), oracle["tb_tur"]);

        // 5. Season audit + CSV report
        let cancel = AtomicBool::new(false);
        let r_season = analyze_season(&season_dir, &cancel).unwrap();
        assert_eq!(r_season["summary"], oracle["season_summary"]);
        let r_csv = season_report_csv(&r_season).unwrap();
        assert_eq!(r_csv, oracle["season_csv"].as_str().unwrap());

        // 6. Waveform PCM bucket summary
        let (r_peaks, r_rms) =
            summarize_samples(&[0, 8192, -16384, 32767, -32768, 4096], 2, 16000).unwrap();
        for (a, b) in r_peaks.iter().zip(oracle["wf_peaks"].as_array().unwrap()) {
            assert!((a - b.as_f64().unwrap()).abs() < 1e-12);
        }
        for (a, b) in r_rms.iter().zip(oracle["wf_rms"].as_array().unwrap()) {
            assert!((a - b.as_f64().unwrap()).abs() < 1e-12);
        }

        // 7. Read-only Turkish dictionary oracle adapter (`OnarmaOnizleme.Review.load`)
        let tr_oracle = inspect_turkish_review_with_oracle(
            &python_path,
            &uygulama_dir,
            &season_dir,
            "Deneme.Dizi.S01E01.tr.srt",
            &cancel,
        )
        .expect("Turkish dictionary oracle succeeds");
        assert!(!tr_oracle.proposals.is_empty());

        let _ = fs::remove_dir_all(&tmp);
    }
}
