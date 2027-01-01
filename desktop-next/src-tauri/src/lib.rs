mod commands;
#[cfg(all(not(test), not(debug_assertions), not(feature = "custom-protocol")))]
compile_error!("Release builds require --features custom-protocol to embed the desktop frontend");
#[cfg(windows)]
pub mod archive;
pub mod contracts;
pub mod file_safety;
#[cfg(windows)]
pub mod media;
pub mod naming;
#[cfg(windows)]
pub mod packaging_smoke;
#[cfg(windows)]
pub mod recovery;
#[cfg(windows)]
pub mod settings;
pub mod subtitle;
#[cfg(windows)]
pub mod system_metrics;
pub mod updates;
#[cfg(windows)]
pub mod native_player;
#[cfg(windows)]
pub mod video_preview;
#[cfg(windows)]
pub mod winhttp;

#[cfg(all(test, windows, debug_assertions))]
mod live_webview;
#[cfg(test)]
mod benchmarks;

// Library tests use Tauri's mock context and do not embed the desktop assets.
#[cfg(not(test))]
#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    #[cfg(windows)]
    if let Some(code) = packaging_smoke::try_handle_cli_verification(std::env::args()) {
        std::process::exit(code);
    }

    let builder = tauri::Builder::default();
    #[cfg(windows)]
    let builder = builder
        .manage(video_preview::StudioVideoPreviewState::default())
        .manage(native_player::NativeVideoPlayerState::default())
        .manage(commands::poster_icon::PosterIconState::default())
        .manage(subtitle::translation::TranslationSessionState::default())
        .manage(commands::subtitle::SubtitleStudioExtras::default())
        .manage(system_metrics::SystemMetricsState::default())
        .manage(commands::release_jobs::ReleaseJobCenter::default())
        .manage(commands::release_integrity::IntegrityJobs::default())
        .manage(commands::release_mkv::ReleaseMkvTools::default())
        .manage(commands::release_recovery::ReleaseRecoveryState::default())
        .on_window_event(|window, event| {
            use tauri::Manager;
            if let Some(player) = window.app_handle().try_state::<native_player::NativeVideoPlayerState>() {
                match event {
                    tauri::WindowEvent::Moved(_) => {
                        if let Ok(hwnd) = window.hwnd() {
                            player.reapply_bounds(hwnd.0 as usize);
                        }
                    }
                    tauri::WindowEvent::Destroyed => {
                        player.close();
                    }
                    _ => {}
                }
            }
        })
        .register_uri_scheme_protocol("mediapreview", video_preview::serve_mediapreview_request);
    #[cfg(all(debug_assertions, windows))]
    let builder = builder
        .manage(commands::archive::DevelopmentArchive::from_environment())
        .manage(commands::naming::rename::DevelopmentRenameState::from_environment())
        .manage(commands::naming::transfer::DevelopmentTransfer::from_environment())
        .manage(commands::providers::DevelopmentProviders::from_environment())
        .manage(commands::media::DevelopmentMedia::from_environment())
        .manage(commands::subtitle::DevelopmentSubtitles::from_environment())
        .manage(commands::recovery::DevelopmentRecovery::from_environment())
        .manage(commands::settings::DevelopmentSettings::from_environment())
        .invoke_handler(tauri::generate_handler![
            commands::get_app_info,
            commands::title::normalize_title,
            commands::naming::preview_development_name,
            commands::naming::rename::prepare_development_rename,
            commands::naming::rename::prepare_development_batch,
            commands::naming::rename::apply_development_rename,
            commands::naming::rename::apply_development_batch,
            commands::naming::rename::open_naming_result_folder,
            commands::naming::rename::open_production_page,
            commands::naming::rename::undo_development_rename,
            commands::naming::rename::list_development_rename_history,
            commands::naming::transfer::prepare_development_transfer,
            commands::naming::transfer::apply_development_transfer,
            commands::naming::transfer::undo_development_transfer,
            commands::naming::transfer::list_development_transfer_history,
            commands::naming::transfer::resume_development_transfer,
            commands::archive::scan_development_archive,
            commands::providers::lookup_development_archive,
            commands::providers::select_development_show,
            commands::media::inspect_development_media,
            commands::media::plan_development_tracks,
            commands::media::apply_development_remux,
            commands::media::sync_development_internal_title,
            commands::media::export_development_track,
            commands::media::merge_development_tracks,
            commands::media::clip_development_video,
            commands::media::stage_development_component,
            commands::media::get_development_media_components,
            commands::subtitle::open_development_subtitle,
            commands::subtitle::transform_development_cues,
            commands::subtitle::suggest_development_overlaps,
            commands::subtitle::inspect_subtitle_quality,
            commands::subtitle::compare_development_subtitles,
            commands::subtitle::audit_development_season,
            commands::subtitle::extract_development_waveform,
            commands::subtitle::inspect_native_turkish_subtitle,
            commands::subtitle::apply_native_turkish_proposals,
            commands::subtitle::diagnose_word_subtitle_connection,
            commands::subtitle::inspect_word_subtitle_cues,
            commands::subtitle::get_translation_session_status,
            commands::subtitle::set_translation_session_key,
            commands::subtitle::clear_translation_session_key,
            commands::subtitle::translate_subtitle_cues_session,
            commands::subtitle::select_studio_preview_video,
            commands::subtitle::preview_pairing_video,
            commands::subtitle::transcode_studio_preview_video,
            commands::subtitle::seek_studio_preview_video,
            commands::subtitle::detect_native_video_engine,
            commands::subtitle::native_video_open,
            commands::subtitle::native_video_set_bounds,
            commands::subtitle::native_video_seek,
            commands::subtitle::native_video_set_pause,
            commands::subtitle::native_video_set_rate,
            commands::subtitle::native_video_set_volume,
            commands::subtitle::native_video_set_audio_track,
            commands::subtitle::native_video_get_status,
            commands::subtitle::native_video_update_subtitles,
            commands::subtitle::native_video_close,
            commands::poster_icon::select_poster_target_folder,
            commands::poster_icon::suggest_last_poster_folder,
            commands::poster_icon::search_tmdb_posters,
            commands::poster_icon::fetch_tmdb_poster_gallery,
            commands::poster_icon::fetch_tmdb_poster_preview,
            commands::poster_icon::apply_poster_folder_icon,
            commands::poster_icon::apply_naming_folder_posters,
            commands::poster_icon::restore_poster_folder_icon,
            commands::poster_icon::enrich_poster_metadata,
        commands::poster_icon::fetch_tmdb_quick_detail,
        commands::poster_icon::open_imdb_page,
            commands::release_mkv::open_naming_item_in_mkv,
            commands::release_mkv::open_release_mkv_folder,
            commands::subtitle::analyze_selected_auto_sync,
            commands::subtitle::analyze_batch_auto_sync,
            commands::subtitle::publish_batch_auto_sync,
            commands::subtitle::preview_selected_subtitle_pairing,
            commands::subtitle::apply_selected_subtitle_pairing,
            commands::subtitle::batch_insert_text_to_selected_srts,
            commands::subtitle::save_studio_draft_session,
            commands::subtitle::load_studio_draft_session,
            commands::subtitle::save_development_dual_subtitles,
            commands::subtitle::save_development_subtitle_versioned,
            commands::subtitle::export_development_subtitle,
            commands::recovery::get_development_operations,
            commands::recovery::cancel_development_operation,
            commands::recovery::scan_development_recovery,
            commands::recovery::preview_development_restore,
            commands::recovery::apply_development_restore,
            commands::settings::load_development_preferences,
            commands::settings::save_development_preferences,
            commands::settings::save_development_dpapi_token,
            commands::settings::migrate_development_legacy_userdata,
            commands::settings::validate_development_session,
            commands::settings::verify_development_release_manifest
        ]);
    #[cfg(all(debug_assertions, not(windows)))]
    let builder = builder
        .invoke_handler(tauri::generate_handler![
            commands::get_app_info,
            commands::title::normalize_title,
            commands::naming::preview_development_name
        ]);
    #[cfg(all(not(debug_assertions), windows))]
    let builder = builder
        .manage(commands::naming::rename::DevelopmentRenameState::new(None))
        .manage(commands::naming::transfer::DevelopmentTransfer::new(None))
        .manage(commands::subtitle::SelectedSubtitle::default())
        .manage(commands::release_preferences::PreferencesLock::default())
        .manage(commands::archive::ArchiveDropState::default())
        .manage(commands::archive::ReleaseRarTools::default())
        .manage(commands::archive::LastScannedArchive::default())
        .on_webview_event(|webview, event| {
            use tauri::{Emitter, Manager};
            if webview.label() == "main" {
                match event {
                    tauri::WebviewEvent::DragDrop(tauri::DragDropEvent::Enter { .. })
                    | tauri::WebviewEvent::DragDrop(tauri::DragDropEvent::Over { .. }) => {
                        let _ = webview.app_handle().emit("mediasist-drag-hover", true);
                    }
                    tauri::WebviewEvent::DragDrop(tauri::DragDropEvent::Leave) => {
                        let _ = webview.app_handle().emit("mediasist-drag-hover", false);
                    }
                    tauri::WebviewEvent::DragDrop(tauri::DragDropEvent::Drop { paths, .. }) => {
                        let _ = webview.app_handle().emit("mediasist-drag-hover", false);
                        if let Some(notice) = webview.state::<commands::archive::ArchiveDropState>().remember(paths) {
                            let _ = webview.app_handle().emit("mediasist-archive-drop", notice);
                        }
                    }
                    _ => {}
                }
            }
        })
        .on_window_event(|window, event| {
            use tauri::{Emitter, Manager};
            if window.label() == "main" {
                match event {
                    tauri::WindowEvent::DragDrop(tauri::DragDropEvent::Enter { .. })
                    | tauri::WindowEvent::DragDrop(tauri::DragDropEvent::Over { .. }) => {
                        let _ = window.app_handle().emit("mediasist-drag-hover", true);
                    }
                    tauri::WindowEvent::DragDrop(tauri::DragDropEvent::Leave) => {
                        let _ = window.app_handle().emit("mediasist-drag-hover", false);
                    }
                    tauri::WindowEvent::DragDrop(tauri::DragDropEvent::Drop { paths, .. }) => {
                        let _ = window.app_handle().emit("mediasist-drag-hover", false);
                        if let Some(notice) = window.state::<commands::archive::ArchiveDropState>().remember(paths) {
                            let _ = window.app_handle().emit("mediasist-archive-drop", notice);
                        }
                    }
                    tauri::WindowEvent::Resized(_) => {
                        commands::release_preferences::sync_window_maximize_state(window);
                    }
                    tauri::WindowEvent::CloseRequested { .. } => {
                        commands::release_preferences::persist_current_window_size(window);
                    }
                    _ => {}
                }
            }
        })
        .setup(|app| {
            use tauri::Emitter;
            commands::release_preferences::apply_saved_window_layout(app.handle());
            let wheel_app = app.handle().clone();
            native_player::set_wheel_callback(move |delta| {
                let _ = wheel_app.emit("mediasist-native-video-wheel", delta);
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::get_app_info,
            commands::naming::preview_development_name,
            commands::archive::scan_release_archive,
            commands::archive::import_release_media_zip,
            commands::archive::import_release_media_archive,
            commands::archive::select_release_rar_tools,
            commands::archive::import_release_media_rar,
            commands::archive::open_dropped_archive,
            commands::archive::discard_dropped_archive,
            commands::archive::lookup_release_archive,
            commands::archive::select_release_show,
            commands::release_integrity::set_archive_integrity_source,
        commands::release_integrity::create_archive_integrity,
            commands::release_integrity::compare_archive_integrity,
            commands::release_integrity::find_archive_duplicates,
            commands::release_integrity::scan_missing_episodes,
            commands::release_integrity::cancel_archive_integrity,
            commands::release_jobs::get_release_operations_snapshot,
            commands::release_jobs::cancel_release_operation,
            commands::release_jobs::clear_release_operation_history,
            commands::release_mkv::select_release_mkv_tools,
            commands::release_mkv::select_release_ffmpeg_tools,
            commands::release_mkv::analyze_release_mkv,
            commands::release_mkv::analyze_dropped_mkv,
            commands::release_mkv::select_release_mkv_embed_srt,
            commands::release_mkv::match_folder_subtitles_for_mkv,
            commands::release_mkv::extract_mkv_subtitle_for_studio,
            commands::release_mkv::stage_mkv_embed_srt_path,
            commands::release_mkv::apply_release_mkv_remux,
            commands::release_mkv::sync_release_mkv_title,
            commands::release_mkv::extract_release_mkv_track,
            commands::release_mkv::extract_release_mkv_tracks,
            commands::release_mkv::clip_release_mkv_video,
            commands::release_mkv::merge_release_mkv_tracks,
            commands::release_recovery::scan_release_recovery_folder,
            commands::release_recovery::export_release_recovery_csv,
            commands::release_recovery::preview_release_backup_restore,
            commands::release_recovery::apply_release_backup_restore,
            commands::release_recovery::undo_release_recovery_journal,
            commands::naming::rename::prepare_selected_rename,
            commands::naming::rename::prepare_selected_batch,
            commands::naming::rename::prepare_selected_folder,
            commands::naming::rename::replan_naming_profile,
            commands::naming::rename::load_naming_presets,
            commands::naming::rename::save_naming_presets,
            commands::naming::rename::inspect_naming_plan,
            commands::naming::rename::revise_naming_target,
            commands::naming::rename::revise_naming_targets_batch,
            commands::naming::rename::retain_naming_plan_sources,
            commands::naming::rename::add_naming_sidecars,
            commands::naming::rename::lookup_naming_episode,
            commands::naming::rename::lookup_archive_series_years,
            commands::naming::rename::search_tvdb_series,
            commands::naming::rename::fetch_candidate_poster_preview,
            commands::naming::rename::search_naming_tmdb,
            commands::naming::rename::prepare_dropped_rename,
            commands::naming::rename::prepare_development_rename,
            commands::naming::rename::prepare_development_batch,
            commands::naming::rename::apply_development_rename,
            commands::naming::rename::apply_development_batch,
            commands::naming::rename::open_naming_result_folder,
            commands::naming::rename::open_production_page,
            commands::naming::rename::undo_development_rename,
            commands::naming::rename::list_development_rename_history,
            commands::naming::transfer::prepare_selected_transfer,
            commands::naming::transfer::apply_development_transfer,
            commands::naming::transfer::undo_development_transfer,
            commands::naming::transfer::list_development_transfer_history,
            commands::naming::transfer::resume_development_transfer,
            commands::subtitle::open_selected_subtitle,
            commands::subtitle::open_selected_subtitle_folder,
            commands::subtitle::switch_selected_subtitle_batch_item,
            commands::poster_icon::select_dropped_poster_folder,
            commands::subtitle::preview_subtitle_recap_batch,
            commands::subtitle::apply_subtitle_recap_batch,
            commands::subtitle::open_dropped_subtitle,
            commands::subtitle::open_subtitle_reference,
            commands::subtitle::audit_selected_subtitle_season,
            commands::subtitle::write_selected_subtitle,
            commands::subtitle::save_translated_subtitle_as,
            commands::subtitle::batch_process_season_subtitles,
            commands::subtitle::save_selected_subtitle_in_place,
            commands::subtitle::embed_studio_subtitle_to_mkv,
            commands::subtitle::search_opensubtitles,
            commands::subtitle::download_opensubtitles_subtitle,
            commands::subtitle::download_opensubtitles_for_pairing,
            commands::subtitle::save_selected_subtitle_pair,
            commands::subtitle::transform_development_cues,
            commands::subtitle::suggest_development_overlaps,
            commands::subtitle::inspect_subtitle_quality,
            commands::subtitle::compare_development_subtitles,
            commands::subtitle::inspect_native_turkish_subtitle,
            commands::subtitle::apply_native_turkish_proposals,
            commands::subtitle::diagnose_word_subtitle_connection,
            commands::subtitle::inspect_word_subtitle_cues,
            commands::subtitle::get_translation_session_status,
            commands::subtitle::set_translation_session_key,
            commands::subtitle::clear_translation_session_key,
            commands::subtitle::translate_subtitle_cues_session,
            commands::subtitle::select_studio_preview_video,
            commands::subtitle::preview_pairing_video,
            commands::subtitle::transcode_studio_preview_video,
            commands::subtitle::seek_studio_preview_video,
            commands::subtitle::detect_native_video_engine,
            commands::subtitle::native_video_open,
            commands::subtitle::native_video_set_bounds,
            commands::subtitle::native_video_seek,
            commands::subtitle::native_video_set_pause,
            commands::subtitle::native_video_set_rate,
            commands::subtitle::native_video_set_volume,
            commands::subtitle::native_video_set_audio_track,
            commands::subtitle::native_video_get_status,
            commands::subtitle::native_video_update_subtitles,
            commands::subtitle::native_video_close,
            commands::poster_icon::select_poster_target_folder,
            commands::poster_icon::suggest_last_poster_folder,
            commands::poster_icon::search_tmdb_posters,
            commands::poster_icon::fetch_tmdb_poster_gallery,
            commands::poster_icon::fetch_tmdb_poster_preview,
            commands::poster_icon::apply_poster_folder_icon,
            commands::poster_icon::apply_naming_folder_posters,
            commands::poster_icon::restore_poster_folder_icon,
            commands::poster_icon::enrich_poster_metadata,
        commands::poster_icon::fetch_tmdb_quick_detail,
        commands::poster_icon::open_imdb_page,
            commands::release_mkv::open_naming_item_in_mkv,
            commands::release_mkv::open_release_mkv_folder,
            commands::subtitle::analyze_selected_auto_sync,
            commands::subtitle::analyze_batch_auto_sync,
            commands::subtitle::publish_batch_auto_sync,
            commands::subtitle::add_subtitle_pairing_sources,
            commands::subtitle::preview_selected_subtitle_pairing,
            commands::subtitle::apply_selected_subtitle_pairing,
            commands::subtitle::batch_insert_text_to_selected_srts,
            commands::subtitle::save_studio_draft_session,
            commands::subtitle::load_studio_draft_session,
            commands::subtitle::select_waveform_tools,
            commands::subtitle::extract_selected_waveform,
            commands::subtitle::place_waveform_boundary,
            commands::release_preferences::load_release_preferences,
            commands::release_preferences::save_release_preferences,
            commands::release_preferences::get_windows_context_menu_status,
            commands::release_preferences::set_windows_context_menu,
            commands::release_preferences::import_release_user_data,
            commands::release_preferences::load_release_service_keys,
            commands::release_preferences::save_release_service_key,
            commands::release_preferences::remove_release_service_key,
            commands::release_preferences::copy_release_service_key,
            commands::release_preferences::reveal_release_service_key,
            commands::release_preferences::get_release_trust_info,
            commands::release_preferences::check_release_online_updates,
            commands::release_preferences::download_release_installer,
            commands::release_preferences::verify_release_signed_manifest,
            commands::release_components::scan_release_components,
            commands::release_components::install_release_component_zip,
            commands::subtitle::compare_development_subtitles
        ]);
    #[cfg(all(not(debug_assertions), not(windows)))]
    let builder = builder.invoke_handler(tauri::generate_handler![commands::get_app_info]);
    builder
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}

#[cfg(test)]
mod ipc_tests {
    use crate::contracts::AppInfo;
    use tauri::{
        WebviewWindowBuilder,
        ipc::{CallbackFn, InvokeBody},
        test::{INVOKE_KEY, get_ipc_response, mock_builder, mock_context, noop_assets},
        webview::InvokeRequest,
    };

    #[test]
    fn app_info_command_round_trips_through_tauri_ipc() {
        let app = mock_builder()
            .invoke_handler(tauri::generate_handler![crate::commands::get_app_info])
            .build(mock_context(noop_assets()))
            .expect("build mock Tauri app");
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default())
            .build()
            .expect("build mock WebView");
        let response = get_ipc_response(
            &webview,
            InvokeRequest {
                cmd: "get_app_info".into(),
                callback: CallbackFn(0),
                error: CallbackFn(1),
                url: "http://tauri.localhost".parse().expect("valid app URL"),
                body: InvokeBody::default(),
                headers: Default::default(),
                invoke_key: INVOKE_KEY.to_string(),
            },
        )
        .expect("IPC command succeeds");
        let info = response
            .deserialize::<AppInfo>()
            .expect("deserialize app info response");

        assert_eq!(info.app_name, "MediAsist");
        assert_eq!(info.build_version, env!("CARGO_PKG_VERSION"));
    }

    #[test]
    #[cfg(debug_assertions)]
    fn naming_preview_round_trips_through_tauri_ipc() {
        use crate::commands::naming;
        use serde_json::json;

        let app = mock_builder()
            .invoke_handler(tauri::generate_handler![naming::preview_development_name])
            .build(mock_context(noop_assets()))
            .expect("build mock Tauri app");
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default())
            .build()
            .expect("build mock WebView");
        let request = |filename: &str| InvokeRequest {
            cmd: "preview_development_name".into(),
            callback: CallbackFn(0),
            error: CallbackFn(1),
            url: "http://tauri.localhost".parse().unwrap(),
            body: InvokeBody::Json(json!({ "filename": filename, "profile": "seriesCompact" })),
            headers: Default::default(),
            invoke_key: INVOKE_KEY.to_string(),
        };
        let response = get_ipc_response(
            &webview,
            request("Bir.Dizi.S01E02.Başlangıç.1080p.x265-Team.mkv"),
        ).unwrap().deserialize::<serde_json::Value>().unwrap();
        assert_eq!(
            response,
            json!({
                "schemaVersion": 1,
                "target": "Bir Dizi/S01/Bir.Dizi.S01E02.Başlangıç.1080p.x265.HEVC-Team.mkv"
            })
        );
        let rejected = get_ipc_response(&webview, request("../outside.mkv")).unwrap_err();
        assert_eq!(rejected["code"], "invalid_input");
    }

    #[test]
    #[cfg(all(windows, debug_assertions))]
    fn two_root_transfer_round_trips_through_tauri_ipc() {
        use crate::{commands::naming::transfer, file_safety::tests::TestDirectory};
        use serde_json::{Value, json};
        let from = TestDirectory::new();
        let to = TestDirectory::new();
        let source = from.0.join("Film.2024.mkv");
        let target = to.0.join("Film.(2024).mkv");
        std::fs::write(&source, b"fixture").unwrap();
        let app = mock_builder().manage(transfer::DevelopmentTransfer::new(Some((
            from.0.clone(), to.0.clone(),
        )))).invoke_handler(tauri::generate_handler![
            transfer::prepare_development_transfer, transfer::apply_development_transfer,
            transfer::undo_development_transfer,
        ]).build(mock_context(noop_assets())).unwrap();
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default()).build().unwrap();
        let request = |cmd: &str, body| InvokeRequest {
            cmd: cmd.into(),
            callback: CallbackFn(0),
            error: CallbackFn(1),
            url: "http://tauri.localhost".parse().unwrap(),
            body: InvokeBody::Json(body),
            headers: Default::default(),
            invoke_key: INVOKE_KEY.to_string(),
        };
        let invoke = |cmd: &str, body| get_ipc_response(&webview, request(cmd, body));
        let planned = invoke("prepare_development_transfer",
            json!({"filename":"Film.2024.mkv","profile":"movie"}))
            .unwrap().deserialize::<Value>().unwrap();
        assert_eq!(planned["target"], "Film.(2024).mkv");
        assert!(source.exists());
        assert!(!target.exists());
        let id = json!({"id":planned["id"]});
        assert_eq!(invoke("apply_development_transfer", id.clone()).unwrap()
            .deserialize::<String>().unwrap(), "Film.(2024).mkv");
        assert!(!source.exists());
        assert_eq!(std::fs::read(&target).unwrap(), b"fixture");
        assert!(invoke("apply_development_transfer", id.clone()).is_err());
        let journal = from.0.join(format!(".mediasist-transfer-{}.jsonl", planned["id"].as_str().unwrap()));
        let mut bytes = std::fs::read(&journal).unwrap();
        bytes.pop();
        std::fs::write(journal, bytes).unwrap();
        let restarted = mock_builder().manage(transfer::DevelopmentTransfer::new(Some((
            from.0.clone(), to.0.clone(),
        )))).invoke_handler(tauri::generate_handler![
            transfer::list_development_transfer_history, transfer::undo_development_transfer,
            transfer::resume_development_transfer
        ]).build(mock_context(noop_assets())).unwrap();
        let restarted_view = WebviewWindowBuilder::new(&restarted, "main", Default::default())
            .build().unwrap();
        let history = || get_ipc_response(&restarted_view, request(
            "list_development_transfer_history", json!({}),
        )).unwrap().deserialize::<Value>().unwrap();
        assert_eq!(history()[0]["status"], "review");
        assert_eq!(history()[0]["canResume"], true);
        assert_eq!(history()[0]["id"], planned["id"]);
        assert_eq!(get_ipc_response(&restarted_view, request("resume_development_transfer", id.clone()))
            .unwrap().deserialize::<String>().unwrap(), "Film.(2024).mkv");
        assert_eq!(history()[0]["status"], "committed");
        let undo = |id| get_ipc_response(&restarted_view, request("undo_development_transfer", id));
        assert_eq!(undo(id.clone()).unwrap()
            .deserialize::<String>().unwrap(), "Film.2024.mkv");
        assert_eq!(std::fs::read(source).unwrap(), b"fixture");
        assert!(!target.exists());
        assert_eq!(history()[0]["status"], "undone");
        let reverse = to.0.join(format!(
            ".mediasist-transfer-undo-{}.jsonl",
            planned["id"].as_str().unwrap()
        ));
        let mut bytes = std::fs::read(&reverse).unwrap();
        bytes.pop();
        std::fs::write(reverse, bytes).unwrap();
        assert_eq!(history()[0]["status"], "review");
        assert_eq!(history()[0]["canResume"], true);
        assert_eq!(history()[0]["resumeUndo"], true);
        assert_eq!(
            get_ipc_response(&restarted_view, request("resume_development_transfer", id.clone()))
                .unwrap().deserialize::<String>().unwrap(),
            "Film.2024.mkv"
        );
        assert_eq!(history()[0]["status"], "undone");
        assert!(undo(id).is_err());
    }

    #[test]
    #[cfg(all(windows, debug_assertions))]
    fn development_rename_rejects_stale_plan_and_consumes_successful_token() {
        use crate::{commands::naming::rename, file_safety::tests::TestDirectory};
        use serde_json::{Value, json};

        let root = TestDirectory::new();
        let filename = "Film.2024.mkv";
        let source = root.0.join(filename);
        let target = root.0.join("Film.(2024).mkv");
        std::fs::write(&source, b"original").unwrap();
        let app = mock_builder()
            .manage(rename::DevelopmentRenameState::new(Some(root.0.clone())))
            .invoke_handler(tauri::generate_handler![
                rename::prepare_development_rename, rename::apply_development_rename,
                rename::undo_development_rename, rename::prepare_development_batch,
                rename::apply_development_batch
            ])
            .build(mock_context(noop_assets())).unwrap();
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default()).build().unwrap();
        let request = |cmd: &str, body| InvokeRequest {
            cmd: cmd.into(),
            callback: CallbackFn(0),
            error: CallbackFn(1),
            url: "http://tauri.localhost".parse().unwrap(),
            body: InvokeBody::Json(body),
            headers: Default::default(),
            invoke_key: INVOKE_KEY.to_string(),
        };
        let prepare = || get_ipc_response(&webview, request("prepare_development_rename",
            json!({"filename":filename,"profile":"movie"})))
            .unwrap().deserialize::<Value>().unwrap();
        let apply = |plan: &Value| get_ipc_response(&webview, request(
            "apply_development_rename", json!({"id":plan["id"]}),
        ));
        let stale = prepare();
        assert!(source.is_file());
        assert!(!target.exists());
        std::fs::write(&source, b"updated").unwrap();
        assert_eq!(apply(&stale).unwrap_err()["code"], "conflict");
        assert!(source.is_file());
        assert!(!target.exists());
        let fresh = prepare();
        let applied = apply(&fresh).unwrap().deserialize::<Value>().unwrap();
        assert_eq!(applied["target"], "Film.(2024).mkv");
        assert!(!source.exists());
        assert_eq!(std::fs::read(&target).unwrap(), b"updated");
        assert_eq!(apply(&fresh).unwrap_err()["code"], "conflict");
        assert!(std::fs::read_dir(&root.0).unwrap().filter_map(Result::ok)
            .any(|entry| entry.file_name().to_string_lossy().starts_with(".mediasist-move-")));
        // A fresh app state has no in-memory receipt from the successful move.
        std::fs::write(root.0.join(".mediasist-move-1-1-1.jsonl"), b"{").unwrap();
        let restarted = mock_builder()
            .manage(rename::DevelopmentRenameState::new(Some(root.0.clone())))
            .invoke_handler(tauri::generate_handler![
                rename::list_development_rename_history, rename::undo_development_rename
            ])
            .build(mock_context(noop_assets())).unwrap();
        let restarted_view = WebviewWindowBuilder::new(&restarted, "main", Default::default())
            .build().unwrap();
        let history = || get_ipc_response(&restarted_view, request(
            "list_development_rename_history", json!({}),
        )).unwrap().deserialize::<Value>().unwrap();
        let before = history();
        assert_eq!(before[0]["id"], applied["id"]);
        assert_eq!(before[0]["status"], "committed");
        assert_eq!(before[0]["canUndo"], true);
        assert_eq!(before[1]["status"], "review");
        assert_eq!(before[1]["canUndo"], false);
        let undo = || get_ipc_response(&restarted_view, request(
            "undo_development_rename", json!({"id":applied["id"]}),
        ));
        std::fs::write(&source, b"collision").unwrap();
        let conflict = undo().unwrap_err();
        assert_eq!(conflict["code"], "conflict");
        assert_eq!(conflict["retryable"], true);
        assert_eq!(std::fs::read(&source).unwrap(), b"collision");
        assert_eq!(std::fs::read(&target).unwrap(), b"updated");
        std::fs::remove_file(&source).unwrap();
        assert_eq!(undo().unwrap().deserialize::<String>().unwrap(), filename);
        assert_eq!(std::fs::read(&source).unwrap(), b"updated");
        assert!(!target.exists());
        assert_eq!(history()[0]["status"], "undone");
        assert_eq!(history()[0]["canUndo"], false);
        assert_eq!(undo().unwrap_err()["code"], "conflict");

        std::fs::write(root.0.join("İkinci.2023.mkv"), b"second").unwrap();
        let batch = get_ipc_response(&webview, request("prepare_development_batch",
            json!({"filenames":[filename,"İkinci.2023.mkv"],"profile":"movie"})))
            .unwrap().deserialize::<Value>().unwrap();
        assert_eq!(batch["moves"].as_array().unwrap().len(), 2);
        assert!(source.exists());
        assert!(!target.exists());
        assert!(apply(&batch).is_err());
        let moved = get_ipc_response(&webview, request(
            "apply_development_batch", json!({"id":batch["id"]}),
        )).unwrap().deserialize::<Value>().unwrap();
        assert_eq!(moved["count"], 2);
        assert_eq!(std::fs::read(&target).unwrap(), b"updated");
        assert_eq!(std::fs::read(root.0.join("İkinci.(2023).mkv")).unwrap(), b"second");
        assert_eq!(history().as_array().unwrap().iter()
            .filter(|entry| entry["status"] == "committed").count(), 2);
    }

    #[test]
    #[cfg(all(windows, debug_assertions))]
    fn archive_scan_round_trips_through_tauri_ipc() {
        use crate::{commands::archive, file_safety::tests::TestDirectory};

        let root = TestDirectory::new();
        std::fs::create_dir(root.0.join("Sezon 1")).unwrap();
        std::fs::write(root.0.join("Sezon 1/Bölüm.mkv"), b"video").unwrap();
        let app = mock_builder()
            .manage(archive::DevelopmentArchive(Some(root.0.clone())))
            .invoke_handler(tauri::generate_handler![archive::scan_development_archive])
            .build(mock_context(noop_assets()))
            .expect("build mock Tauri app");
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default())
            .build()
            .expect("build mock WebView");
        let response = get_ipc_response(
            &webview,
            InvokeRequest {
                cmd: "scan_development_archive".into(),
                callback: CallbackFn(0),
                error: CallbackFn(1),
                url: "http://tauri.localhost".parse().unwrap(),
                body: InvokeBody::default(),
                headers: Default::default(),
                invoke_key: INVOKE_KEY.to_string(),
            },
        )
        .expect("scan archive through IPC")
        .deserialize::<serde_json::Value>()
        .unwrap();
        assert_eq!(response["schemaVersion"], 1);
        assert_eq!(response["files"], 1);
        assert_eq!(response["bytes"], "5");
        assert_eq!(response["issues"], 0);
        assert_eq!(response["sample"][0]["path"], "Sezon 1/Bölüm.mkv");
        assert_eq!(response["videoFiles"], 1);
        assert_eq!(response["mediaGroupCount"], 1);
        assert_eq!(response["mediaGroups"][0]["title"], "Bölüm");
        assert_eq!(response["mediaGroups"][0]["series"], false);
        assert_eq!(std::fs::read(root.0.join("Sezon 1/Bölüm.mkv")).unwrap(), b"video");
    }

    #[test]
    #[cfg(all(windows, debug_assertions))]
    fn cached_provider_lookup_and_selection_round_trip_through_ipc() {
        use crate::{commands::{archive::DevelopmentArchive, providers}, file_safety::tests::TestDirectory};
        use serde_json::json;
        let root = TestDirectory::new();
        let cache = root.0.join("arsiv_analiz.json");
        std::fs::write(root.0.join("Dizi.2024.S01E01.mkv"), b"video").unwrap();
        let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_secs_f64();
        std::fs::write(&cache, json!({
            "version":1,
            "records":{"development|Dizi|2024|Dizi":{
                "lookup_version":crate::archive::providers::TVMAZE_LOOKUP_VERSION, "tvmaze_at":now,
                "tvmaze":{"match_status":"Eşleşme gerekli","episodes":[],
                    "candidates":[{"id":9,"name":"Dizi","premiered":"2024-01-01"}]},
            }}
        }).to_string()).unwrap();
        let app = mock_builder()
            .manage(providers::DevelopmentProviders { settings: Some(root.0.clone()), omdb_key: None })
            .manage(DevelopmentArchive(Some(root.0.clone())))
            .invoke_handler(tauri::generate_handler![
                providers::lookup_development_archive, providers::select_development_show
            ])
            .build(mock_context(noop_assets())).unwrap();
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default()).build().unwrap();
        let request = |cmd: &str, body| InvokeRequest {
            cmd: cmd.into(),
            callback: CallbackFn(0),
            error: CallbackFn(1),
            url: "http://tauri.localhost".parse().unwrap(),
            body: InvokeBody::Json(body),
            headers: Default::default(),
            invoke_key: INVOKE_KEY.to_string(),
        };
        let result = get_ipc_response(&webview, request(
            "lookup_development_archive", json!({"title":"Dizi","year":"2024","series":true}),
        )).unwrap().deserialize::<serde_json::Value>().unwrap();
        assert_eq!(result["candidates"][0]["id"], 9);
        assert_eq!(result["imdbStatus"], "OMDb anahtarı gerekli");
        assert_eq!(result["warnings"], 0);
        assert!(get_ipc_response(&webview, request(
            "select_development_show", json!({"title":"Dizi","year":"2024","showId":10}),
        )).is_err());
        get_ipc_response(&webview, request(
            "select_development_show", json!({"title":"Dizi","year":"2024","showId":9}),
        )).unwrap();
        let mut updated: serde_json::Value = serde_json::from_slice(&std::fs::read(&cache).unwrap()).unwrap();
        assert_eq!(updated["records"]["development|Dizi|2024|Dizi"]["selected_show_id"], 9);
        assert_eq!(updated["records"]["development|Dizi|2024|Dizi"]["tvmaze_at"], 0);
        let entry = &mut updated["records"]["development|Dizi|2024|Dizi"];
        entry["tvmaze_at"] = json!(now);
        entry["tvmaze"] = json!({
            "match_status":"Eşleşti","show_id":9,"episodes":[
                {"season":1,"number":1,"airdate":"2024-01-01"},
                {"season":1,"number":2,"airdate":"2024-01-02"}
            ]
        });
        std::fs::write(&cache, updated.to_string()).unwrap();
        let result = get_ipc_response(&webview, request(
            "lookup_development_archive", json!({"title":"Dizi","year":"2024","series":true}),
        )).unwrap().deserialize::<serde_json::Value>().unwrap();
        assert_eq!(result["coverage"], json!({"expected":2,"missingCount":1,"missing":["S01E02"]}));
    }

    #[test]
    #[cfg(debug_assertions)]
    fn native_title_round_trips_through_tauri_ipc() {
        use crate::{
            commands::title,
            contracts::{AppEvent, TaskState},
        };
        use serde_json::json;
        use std::{sync::mpsc, time::Duration};
        use tauri::Listener;

        let app = mock_builder()
            .invoke_handler(tauri::generate_handler![title::normalize_title])
            .build(mock_context(noop_assets()))
            .expect("build mock Tauri app");
        let (send, receive) = mpsc::channel();
        app.listen("mediasist://task-progress", move |event| {
            send.send(
                serde_json::from_str::<AppEvent>(event.payload()).expect("decode task event"),
            )
            .expect("receive task event");
        });
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default())
            .build()
            .expect("build mock WebView");
        let result = get_ipc_response(
            &webview,
            InvokeRequest {
                cmd: "normalize_title".into(),
                callback: CallbackFn(0),
                error: CallbackFn(1),
                url: "http://tauri.localhost".parse().expect("valid app URL"),
                body: InvokeBody::Json(json!({ "title": "  Bir Film Adı  " })),
                headers: Default::default(),
                invoke_key: INVOKE_KEY.to_string(),
            },
        )
        .expect("normalize title through IPC");
        assert_eq!(result.deserialize::<String>().unwrap(), "Bir.Film.Adı");
        let receive_event = || {
            let AppEvent::TaskProgress(event) = receive
                .recv_timeout(Duration::from_secs(1))
                .expect("task event");
            assert_eq!(event.schema_version, 1);
            assert_eq!(event.payload.completed, None);
            assert_eq!(event.payload.total, None);
            event
        };
        let started = receive_event();
        let completed = receive_event();
        assert_eq!(started.payload.state, TaskState::Running);
        assert_eq!(completed.payload.state, TaskState::Succeeded);
        assert_eq!(started.payload.task_id, completed.payload.task_id);
        assert_ne!(started.event_id, completed.event_id);
    }

    #[test]
    #[cfg(all(windows, debug_assertions))]
    fn media_components_command_round_trips_through_ipc() {
        use crate::commands::media::{self, DevelopmentMedia};
        let app = mock_builder()
            .manage(DevelopmentMedia {
                media_root: None,
                tools_root: None,
                extra_tool_roots: Vec::new(),
            })
            .invoke_handler(tauri::generate_handler![
                media::get_development_media_components
            ])
            .build(mock_context(noop_assets()))
            .expect("build mock Tauri app");
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default())
            .build()
            .expect("build mock WebView");
        let response = get_ipc_response(
            &webview,
            InvokeRequest {
                cmd: "get_development_media_components".into(),
                callback: CallbackFn(0),
                error: CallbackFn(1),
                url: "http://tauri.localhost".parse().unwrap(),
                body: InvokeBody::default(),
                headers: Default::default(),
                invoke_key: INVOKE_KEY.to_string(),
            },
        )
        .expect("get media components through IPC");
        let summary: serde_json::Value = response.deserialize().unwrap();
        assert_eq!(summary["schemaVersion"], 1);
        assert!(summary["groups"].as_array().is_some());
    }

    #[test]
    #[cfg(all(windows, debug_assertions))]
    fn subtitle_commands_round_trip_through_ipc() {
        use crate::commands::subtitle::{self, DevelopmentSubtitles};
        use serde_json::json;

        let tmp = std::env::temp_dir().join(format!(
            "mediasist_ipc_sub_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&tmp).unwrap();
        std::fs::write(
            tmp.join("bolum.srt"),
            "1\r\n00:00:01,000 --> 00:00:02,500\r\nMerhaba İstanbul\r\n",
        )
        .unwrap();

        let app = mock_builder()
            .manage(DevelopmentSubtitles {
                root: Some(tmp.clone()),
            })
            .invoke_handler(tauri::generate_handler![
                subtitle::open_development_subtitle,
                subtitle::compare_development_subtitles,
                subtitle::export_development_subtitle
            ])
            .build(mock_context(noop_assets()))
            .expect("build mock Tauri app");
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default())
            .build()
            .expect("build mock WebView");

        let opened: serde_json::Value = get_ipc_response(
            &webview,
            InvokeRequest {
                cmd: "open_development_subtitle".into(),
                callback: CallbackFn(0),
                error: CallbackFn(1),
                url: "http://tauri.localhost".parse().unwrap(),
                body: InvokeBody::Json(json!({ "relative": "bolum.srt" })),
                headers: Default::default(),
                invoke_key: INVOKE_KEY.to_string(),
            },
        )
        .expect("open subtitle through IPC")
        .deserialize()
        .unwrap();

        assert_eq!(opened["format"], "SRT");
        assert_eq!(opened["cues"][0]["text"], "Merhaba İstanbul");

        let exported: String = get_ipc_response(
            &webview,
            InvokeRequest {
                cmd: "export_development_subtitle".into(),
                callback: CallbackFn(0),
                error: CallbackFn(1),
                url: "http://tauri.localhost".parse().unwrap(),
                body: InvokeBody::Json(json!({
                    "sourceRelative": "bolum.srt",
                    "targetRelative": "bolum.vtt",
                    "cues": opened["cues"],
                })),
                headers: Default::default(),
                invoke_key: INVOKE_KEY.to_string(),
            },
        )
        .expect("export vtt through IPC")
        .deserialize()
        .unwrap();

        assert_eq!(exported, "bolum.vtt");
        assert!(tmp.join("bolum.vtt").is_file());
        let _ = std::fs::remove_dir_all(&tmp);
    }

    #[test]
    #[cfg(all(windows, debug_assertions))]
    fn settings_commands_round_trip_through_ipc() {
        use crate::{
            commands::settings::{self, DevelopmentSettings},
            updates::{TRUSTED_SIGNING_PUBLIC_KEY, UpdateConfig},
        };
        use serde_json::json;

        let tmp = std::env::temp_dir().join(format!(
            "mediasist_ipc_set_{:x}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&tmp).unwrap();

        let app = mock_builder()
            .manage(DevelopmentSettings {
                data_root: Some(tmp.clone()),
                legacy_root: None,
                update_config: UpdateConfig::default(),
            })
            .invoke_handler(tauri::generate_handler![
                settings::load_development_preferences,
                settings::save_development_preferences
            ])
            .build(mock_context(noop_assets()))
            .expect("build mock Tauri app");
        let webview = WebviewWindowBuilder::new(&app, "main", Default::default())
            .build()
            .expect("build mock WebView");

        let saved: serde_json::Value = get_ipc_response(
            &webview,
            InvokeRequest {
                cmd: "save_development_preferences".into(),
                callback: CallbackFn(0),
                error: CallbackFn(1),
                url: "http://tauri.localhost".parse().unwrap(),
                body: InvokeBody::Json(json!({
                    "preferences": { "theme": "Koyu", "ui_font_size": "Büyük" }
                })),
                headers: Default::default(),
                invoke_key: INVOKE_KEY.to_string(),
            },
        )
        .expect("save preferences through IPC")
        .deserialize()
        .unwrap();
        assert_eq!(saved["theme"], "Koyu");
        assert_eq!(saved["ui_font_size"], "Büyük");

        let loaded: serde_json::Value = get_ipc_response(
            &webview,
            InvokeRequest {
                cmd: "load_development_preferences".into(),
                callback: CallbackFn(0),
                error: CallbackFn(1),
                url: "http://tauri.localhost".parse().unwrap(),
                body: InvokeBody::default(),
                headers: Default::default(),
                invoke_key: INVOKE_KEY.to_string(),
            },
        )
        .expect("load preferences through IPC")
        .deserialize()
        .unwrap();
        assert_eq!(loaded["preferences"]["theme"], "Koyu");
        assert_eq!(
            loaded["trustedSigningPublicKey"],
            TRUSTED_SIGNING_PUBLIC_KEY
        );

        let _ = std::fs::remove_dir_all(&tmp);
    }
}
