pub mod audio_names;
pub mod components;
pub mod export;
pub mod inspection;
pub mod metadata;
pub mod process;
pub mod remux;
pub mod tools;
pub mod tracks;
pub mod versions;

pub use audio_names::{
    EMBED_PREFIX, TrackMetadataChanges, embedded_uid, inferred_language, is_embedded,
    language_label, metadata_changes, planning_language, stored_code, track_name_update,
};
pub use components::{
    ComponentInstallError, ComponentInstallResult, ComponentStagingPlan, MediaComponentsSummary,
    check_components, install_local_reviewed_zip, is_approved_component_url,
    is_managed_destination, stage_component_archive,
};
pub use export::{ExportError, ExportResult, MergeSelection, clip_video, extract_track, merge_tracks};
pub use inspection::{InspectionError, MediaReport, MediaTrack, inspect_ffprobe, inspect_mkvmerge};
pub use metadata::{MetadataError, TitleSyncResult, sync_internal_title};
pub use process::ToolProcessError;
pub use remux::{EmbedSubtitlePlan, RemuxError, RemuxPlan, RemuxResult, remux_mkv};
pub use tools::{MediaTool, ToolDiscovery, ToolLocation, ToolOrigin};
pub use tracks::{
    ExpectedDefaultSubtitle, SubtitlePlan, VerifyError, plan_subtitles, verify_remux,
    verify_remux_detailed,
};
pub use versions::{GroupStatus, ProbeError, ToolGroup, ToolVersion, check_tool_group};

#[cfg(test)]
mod integration_tests {
    use super::*;
    use std::{fs, path::Path, process::Command, sync::atomic::AtomicBool};

    #[test]
    #[ignore = "requires MEDIASIST_TEST_FFPROBE_DIR and MEDIASIST_TEST_MKVMERGE_DIR"]
    fn real_tools_remux_embed_title_sync_export_merge_clip_and_preserve_source_on_failure() {
        let ff_dir = std::env::var_os("MEDIASIST_TEST_FFPROBE_DIR")
            .expect("set MEDIASIST_TEST_FFPROBE_DIR");
        let mkv_dir = std::env::var_os("MEDIASIST_TEST_MKVMERGE_DIR")
            .expect("set MEDIASIST_TEST_MKVMERGE_DIR");
        let ff_dir = Path::new(&ff_dir);
        let mkv_dir = Path::new(&mkv_dir);

        let root = std::env::temp_dir().join(format!(
            "mediasist_stage6_real_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&root).unwrap();

        let sub_en = root.join("en.srt");
        let sub_fr = root.join("fr.srt");
        let sub_ext_tr = root.join("ext_tr.srt");
        fs::write(&sub_en, "1\r\n00:00:00,100 --> 00:00:00,900\r\nHello\r\n").unwrap();
        fs::write(&sub_fr, "1\r\n00:00:00,100 --> 00:00:00,900\r\nBonjour\r\n").unwrap();
        let tr_bytes = "1\r\n00:00:00,100 --> 00:00:00,900\r\nMerhaba Türkçe\r\n".as_bytes();
        fs::write(&sub_ext_tr, tr_bytes).unwrap();
        let tr_sha = remux::sha256_bytes(tr_bytes);

        let raw_mp4 = root.join("raw.mp4");
        let status = Command::new(ff_dir.join("ffmpeg.exe"))
            .args([
                "-v", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=64x64:d=2:r=25",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", "2",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac",
            ])
            .arg(&raw_mp4)
            .status()
            .expect("spawn ffmpeg fixture");
        assert!(status.success());

        let mkv_name = "Örnek.Dizi.S01E01.mkv";
        let mkv_full = root.join(mkv_name);
        let status = Command::new(mkv_dir.join("mkvmerge.exe"))
            .arg("-o")
            .arg(&mkv_full)
            .arg("--language")
            .arg("1:eng")
            .arg("--track-name")
            .arg("1:English")
            .arg(&raw_mp4)
            .arg("--language")
            .arg("0:eng")
            .arg("--track-name")
            .arg("0:English")
            .arg(&sub_en)
            .arg("--language")
            .arg("0:fra")
            .arg("--track-name")
            .arg("0:Français")
            .arg(&sub_fr)
            .status()
            .expect("spawn mkvmerge fixture");
        assert!(status.success());

        let cancel = AtomicBool::new(false);
        let before_bytes = fs::read(&mkv_full).unwrap();

        // 1. Failure check: tampered external SRT hash must NOT mutate source MKV!
        let report = inspect_mkvmerge(mkv_dir, &root, mkv_name, &cancel).unwrap();
        let sub_plan = plan_subtitles(&report);
        assert_eq!(sub_plan.kept.len(), 1); // English kept, French removed
        assert_eq!(sub_plan.removed.len(), 1);

        let bad_plan = RemuxPlan {
            kept_subtitles: sub_plan.kept.clone(),
            default_subtitle_id: sub_plan.default_id,
            default_audio_id: None,
            audio_kept: None,
            audio_names: None,
            track_languages: None,
            embed_subtitle: Some(EmbedSubtitlePlan {
                relative_path: "ext_tr.srt".into(),
                sha256: "0".repeat(64),
                language: None,
                track_name: None,
            }),
            normalize_audio_names: Some(true),
            keep_backup: Some(true),
        };
        assert!(matches!(
            remux_mkv(mkv_dir, &root, mkv_name, &bad_plan, &cancel),
            Err(RemuxError::ExternalSubtitleChanged)
        ));
        assert_eq!(fs::read(&mkv_full).unwrap(), before_bytes);

        // 2. Valid remux + external Turkish SRT embed + redundant English track name cleanup
        let good_plan = RemuxPlan {
            kept_subtitles: sub_plan.kept.clone(),
            default_subtitle_id: sub_plan.default_id,
            default_audio_id: None,
            audio_kept: None,
            audio_names: None,
            track_languages: None,
            embed_subtitle: Some(EmbedSubtitlePlan {
                relative_path: "ext_tr.srt".into(),
                sha256: tr_sha,
                language: None,
                track_name: None,
            }),
            normalize_audio_names: Some(true),
            keep_backup: Some(true),
        };
        let remux_res = remux_mkv(mkv_dir, &root, mkv_name, &good_plan, &cancel)
            .expect("remux with embedded Turkish SRT succeeds");
        assert_eq!(remux_res.verified_subtitles, 2);
        assert_eq!(remux_res.verified_audio, 1);
        assert!(remux_res.backup.is_some());

        // 3. Internal title sync via mkvpropedit
        let title_res = sync_internal_title(mkv_dir, &root, mkv_name, &cancel)
            .expect("sync internal title succeeds");
        assert_eq!(title_res.title, "Örnek.Dizi.S01E01");

        // 4. Track extraction (SRT subtitle + WAV audio) & clip & merge
        let ff_report = inspect_ffprobe(ff_dir, &root, mkv_name, &cancel).unwrap();
        let sub_stream_id = ff_report
            .tracks
            .iter()
            .find(|t| t.kind == "subtitle")
            .unwrap()
            .id;
        let audio_stream_id = ff_report
            .tracks
            .iter()
            .find(|t| t.kind == "audio")
            .unwrap()
            .id;
        let video_stream_id = ff_report
            .tracks
            .iter()
            .find(|t| t.kind == "video")
            .unwrap()
            .id;

        let ext_srt_res = extract_track(
            ff_dir,
            &root,
            mkv_name,
            sub_stream_id,
            "SRT",
            "extracted.srt",
            &cancel,
        )
        .expect("extract subtitle track");
        assert!(ext_srt_res.bytes > 0);

        let ext_wav_res = extract_track(
            ff_dir,
            &root,
            mkv_name,
            audio_stream_id,
            "WAV",
            "extracted.wav",
            &cancel,
        )
        .expect("extract audio track");
        assert!(ext_wav_res.bytes > 0);

        // Failure check: clip beyond duration preserves source and creates no output
        let post_title_bytes = fs::read(&mkv_full).unwrap();
        assert!(clip_video(
            ff_dir,
            &root,
            mkv_name,
            0,
            10_000,
            "MP4",
            "bad_clip.mp4",
            &cancel
        )
        .is_err());
        assert!(!root.join("bad_clip.mp4").exists());
        assert_eq!(fs::read(&mkv_full).unwrap(), post_title_bytes);

        let clip_res = clip_video(
            ff_dir,
            &root,
            mkv_name,
            0,
            1_000,
            "MP4",
            "good_clip.mp4",
            &cancel,
        )
        .expect("clip 1 second video");
        assert!(clip_res.bytes > 0);

        let merge_res = merge_tracks(
            ff_dir,
            &root,
            &[
                MergeSelection {
                    relative: mkv_name.into(),
                    track_id: video_stream_id,
                },
                MergeSelection {
                    relative: mkv_name.into(),
                    track_id: sub_stream_id,
                },
            ],
            "merged_out.mkv",
            &cancel,
        )
        .expect("merge video + subtitle");
        assert!(merge_res.bytes > 0);

        let _ = fs::remove_dir_all(&root);
    }
}
