"""Run focused PR tests; unknown/shared changes conservatively run all tests."""
import subprocess
import sys
from pathlib import Path

SLOW_SPLITS = {'test_inline_utilities.py': ['test_inline_utilities_part1.py', 'test_inline_utilities_part2.py'], 'test_integrated_2.py': ['test_integrated_2_part1.py', 'test_integrated_2_part2.py'], 'test_integrated_3.py': ['test_integrated_3_part1.py', 'test_integrated_3_part2.py'], 'test_integrated_4.py': ['test_integrated_4_part1.py', 'test_integrated_4_part2.py'], 'test_linked_video_3.py': ['test_linked_video_3_part1.py', 'test_linked_video_3_part2.py'], 'test_rar_4.py': ['test_rar_4_part1.py', 'test_rar_4_part2.py'], 'test_safety_and_zip_7.py': ['test_safety_and_zip_7_part1.py', 'test_safety_and_zip_7_part2.py'], 'test_studio_advanced_3.py': ['test_studio_advanced_3_part1.py', 'test_studio_advanced_3_part2.py'], 'test_studio_advanced_4.py': ['test_studio_advanced_4_part1.py', 'test_studio_advanced_4_part2.py'], 'test_translation_connection.py': ['test_translation_connection_part1.py', 'test_translation_connection_part2.py', 'test_translation_connection_part3.py']}

MAPPING = {
    'MedyaBilesenResmi.py': ['test_official_media_install.py', 'test_media_build_pipeline_contract.py', 'test_lightweight_media_runtime.py'],
    'MedyaBilesenKurulumu.py': ['test_media_component_staging.py', 'test_media_component_local_import.py', 'test_official_media_install.py'],
    'MedyaBilesenUyumlulugu.py': ['test_media_component_compatibility.py', 'test_official_media_install.py'],
    'MedyaBilesenleri.py': ['test_media_component_discovery.py', 'test_lightweight_media_runtime.py'],
    'MedyaBilesenPinleri.py': ['test_lightweight_build_contract.py', 'test_media_component_local_import.py', 'test_official_media_install.py'],
    'MedyaBilesenDagitim.py': ['test_component_release_catalog.py', 'test_media_build_pipeline_contract.py'],
    'MedyaBilesenGorunum.py': ['test_media_component_discovery.py', 'test_official_media_install.py'],
    'BilesenYollari.py': ['test_lightweight_media_runtime.py', 'test_official_media_install.py'],

    'AltyaziCeviriBaglantisi.py': ['test_translation_connection.py','test_reference_composition_1.py','test_reference_composition_2.py','test_reference_composition_3.py','test_reference_composition_4.py','test_reference_composition_5.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py'],
    'OrtakStudioAraclari.py': ['test_reference_composition_1.py','test_reference_composition_2.py','test_reference_composition_3.py','test_reference_composition_4.py','test_reference_composition_5.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py','test_studio_workbench_1.py','test_studio_workbench_2.py','test_studio_workbench_3.py','test_compact_format_menu_1.py', 'test_compact_format_menu_2.py', 'test_compact_format_menu_3.py', 'test_compact_format_menu_4.py', 'test_compact_format_menu_5.py'],
    'ReferansYerlesim.py': ['test_translation_connection.py','test_reference_composition_1.py','test_reference_composition_2.py','test_reference_composition_3.py','test_reference_composition_4.py','test_reference_composition_5.py','test_subtitle_export_formats.py','test_studio_workbench_1.py','test_studio_workbench_2.py','test_studio_workbench_3.py','test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py','test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py','test_compact_format_menu_1.py', 'test_compact_format_menu_2.py', 'test_compact_format_menu_3.py', 'test_compact_format_menu_4.py', 'test_compact_format_menu_5.py','test_encoding_and_speed.py'],
    'ReferansSimgeleri.py': ['test_reference_icons.py','test_reference_composition_1.py','test_reference_composition_2.py','test_reference_composition_3.py','test_reference_composition_4.py','test_reference_composition_5.py','test_theme_paths.py'],
    'AltyaziDisAktar.py': ['test_subtitle_export_formats.py','test_subtitle_quick_format.py'],
    'GorselTema.py': ['test_theme_paths.py','test_compact_format_menu_1.py', 'test_compact_format_menu_2.py', 'test_compact_format_menu_3.py', 'test_compact_format_menu_4.py', 'test_compact_format_menu_5.py','test_studio_workbench_1.py','test_studio_workbench_2.py','test_studio_workbench_3.py','test_encoding_and_speed.py','test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'ProfilYerlesimi.py': ['test_naming_options_ux.py','test_naming_usability_1.py', 'test_naming_usability_2.py', 'test_naming_usability_3.py'],
    'AltyaziCakisma.py': ['test_overlap_suggestions.py','test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'StudioYerlesimi.py': ['test_studio_workbench_1.py','test_studio_workbench_2.py','test_studio_workbench_3.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py','test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py','test_ass_preview_1.py', 'test_ass_preview_2.py', 'test_ass_preview_3.py','test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'VideoHizi.py': ['test_encoding_and_speed.py','test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py'],
    'AltyaziKodlama.py': ['test_encoding_and_speed.py','test_subtitle_quick_format.py'],
    'AltyaziBicimIslemleri.py': ['test_symbols_and_colors_1.py', 'test_symbols_and_colors_2.py', 'test_symbols_and_colors_3.py', 'test_symbols_and_colors_4.py','test_reference_composition_1.py','test_reference_composition_2.py','test_reference_composition_3.py','test_reference_composition_4.py','test_reference_composition_5.py','test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_subtitle_position_tools_1.py', 'test_subtitle_position_tools_2.py', 'test_subtitle_position_tools_3.py', 'test_subtitle_position_tools_4.py', 'test_subtitle_quick_format.py'],
    'AltyaziEsleme.py': ['test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py', 'test_pairing_controls_1.py', 'test_pairing_controls_2.py', 'test_pairing_controls_3.py', 'test_pairing_controls_4.py', 'test_safety_and_zip_1.py', 'test_safety_and_zip_2.py', 'test_safety_and_zip_3.py', 'test_safety_and_zip_4.py', 'test_safety_and_zip_5.py', 'test_safety_and_zip_6.py', 'test_safety_and_zip_7.py', 'test_safety_and_zip_8.py', 'test_subtitle_destination_1.py', 'test_subtitle_destination_2.py', 'test_subtitle_destination_3.py', 'test_subtitle_destination_4.py'],
    'AltyaziEslemeEkrani.py': ['test_embedded_panels_1.py', 'test_embedded_panels_2.py', 'test_embedded_panels_3.py', 'test_embedded_panels_4.py', 'test_media_inputs_1.py', 'test_media_inputs_2.py', 'test_media_inputs_3.py', 'test_media_inputs_4.py', 'test_pairing_controls_1.py', 'test_pairing_controls_2.py', 'test_pairing_controls_3.py', 'test_pairing_controls_4.py', 'test_subtitle_destination_1.py', 'test_subtitle_destination_2.py', 'test_subtitle_destination_3.py', 'test_subtitle_destination_4.py'],
    'IceriAktarmaEkrani.py': ['test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py', 'test_media_inputs_1.py', 'test_media_inputs_2.py', 'test_media_inputs_3.py', 'test_media_inputs_4.py', 'test_pairing_controls_1.py', 'test_pairing_controls_2.py', 'test_pairing_controls_3.py', 'test_pairing_controls_4.py', 'test_safety_and_zip_1.py', 'test_safety_and_zip_2.py', 'test_safety_and_zip_3.py', 'test_safety_and_zip_4.py', 'test_safety_and_zip_5.py', 'test_safety_and_zip_6.py', 'test_safety_and_zip_7.py', 'test_safety_and_zip_8.py'],
    'ModernModuller.py': ['test_official_media_install.py','test_media_component_discovery.py','test_history_search.py','test_archive_preview_ux.py','test_archive_controls.py', 'test_embedded_panels_1.py', 'test_embedded_panels_2.py', 'test_embedded_panels_3.py', 'test_embedded_panels_4.py', 'test_inplace_archive_1.py', 'test_inplace_archive_2.py', 'test_inplace_archive_3.py', 'test_inplace_archive_4.py', 'test_inplace_archive_5.py', 'test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py', 'test_integrity_ui.py', 'test_media_inputs_1.py', 'test_media_inputs_2.py', 'test_media_inputs_3.py', 'test_media_inputs_4.py', 'test_missing_sources_ui.py', 'test_modern.py', 'test_naming_usability_1.py', 'test_naming_usability_2.py', 'test_naming_usability_3.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'AltyaziOncekiBolumKalibi.py': ['test_recap_pronunciation.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'AltyaziOncekiBolum.py': ['test_recap_pronunciation.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'ModernArayuz.py': ['test_symbols_and_colors_1.py', 'test_symbols_and_colors_2.py', 'test_symbols_and_colors_3.py', 'test_symbols_and_colors_4.py','test_reference_composition_1.py','test_reference_composition_2.py','test_reference_composition_3.py','test_reference_composition_4.py','test_reference_composition_5.py','test_naming_options_ux.py','test_studio_workbench_1.py','test_studio_workbench_2.py','test_studio_workbench_3.py','test_encoding_and_speed.py','test_compact_format_menu_1.py', 'test_compact_format_menu_2.py', 'test_compact_format_menu_3.py', 'test_compact_format_menu_4.py', 'test_compact_format_menu_5.py', 'test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py', 'test_embedded_panels_1.py', 'test_embedded_panels_2.py', 'test_embedded_panels_3.py', 'test_embedded_panels_4.py', 'test_modern.py', 'test_pairing_controls_1.py', 'test_pairing_controls_2.py', 'test_pairing_controls_3.py', 'test_pairing_controls_4.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_sub_to_srt_1.py','test_sub_to_srt_2.py','test_sub_to_srt_3.py','test_sub_to_srt_4.py','test_sub_to_srt_5.py', 'test_subtitle_position_tools_1.py', 'test_subtitle_position_tools_2.py', 'test_subtitle_position_tools_3.py', 'test_subtitle_position_tools_4.py', 'test_theme_paths.py', 'test_update_sidebar_status.py'],
    'update_ui.py': ['test_embedded_panels_1.py', 'test_embedded_panels_2.py', 'test_embedded_panels_3.py', 'test_embedded_panels_4.py', 'test_modern.py'],
    'release_updater.py': ['test_embedded_panels_1.py', 'test_embedded_panels_2.py', 'test_embedded_panels_3.py', 'test_embedded_panels_4.py'],
    'CompactFormatMenu.py': ['test_symbols_and_colors_1.py', 'test_symbols_and_colors_2.py', 'test_symbols_and_colors_3.py', 'test_symbols_and_colors_4.py','test_reference_composition_1.py','test_reference_composition_2.py','test_reference_composition_3.py','test_reference_composition_4.py','test_reference_composition_5.py','test_compact_format_menu_1.py', 'test_compact_format_menu_2.py', 'test_compact_format_menu_3.py', 'test_compact_format_menu_4.py', 'test_compact_format_menu_5.py', 'test_subtitle_position_tools_1.py', 'test_subtitle_position_tools_2.py', 'test_subtitle_position_tools_3.py', 'test_subtitle_position_tools_4.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'SubtitleRendu.py': ['test_ass_preview_1.py', 'test_ass_preview_2.py', 'test_ass_preview_3.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'VideoOnizleme.py': ['test_encoding_and_speed.py','test_ass_preview_1.py', 'test_ass_preview_2.py', 'test_ass_preview_3.py', 'test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py', 'test_live_preview.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_sub_to_srt_1.py','test_sub_to_srt_2.py','test_sub_to_srt_3.py','test_sub_to_srt_4.py','test_sub_to_srt_5.py'],
    'AssDisAktarim.py': ['test_ass_preview_1.py', 'test_ass_preview_2.py', 'test_ass_preview_3.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_subtitle_quick_format.py'],
    'YerindeArsiv.py': ['test_inplace_archive_1.py', 'test_inplace_archive_2.py', 'test_inplace_archive_3.py', 'test_inplace_archive_4.py', 'test_inplace_archive_5.py', 'test_regressions_1.py', 'test_regressions_2.py', 'test_regressions_3.py', 'test_safety_and_zip_1.py', 'test_safety_and_zip_2.py', 'test_safety_and_zip_3.py', 'test_safety_and_zip_4.py', 'test_safety_and_zip_5.py', 'test_safety_and_zip_6.py', 'test_safety_and_zip_7.py', 'test_safety_and_zip_8.py'],
    'SubMetin.py': ['test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_sub_to_srt_1.py','test_sub_to_srt_2.py','test_sub_to_srt_3.py','test_sub_to_srt_4.py','test_sub_to_srt_5.py', 'test_subtitle_quick_format.py'],
    'DualStudio.py': ['test_studio_workbench_1.py','test_studio_workbench_2.py','test_studio_workbench_3.py','test_encoding_and_speed.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py', 'test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py', 'test_sub_to_srt_1.py','test_sub_to_srt_2.py','test_sub_to_srt_3.py','test_sub_to_srt_4.py','test_sub_to_srt_5.py'],
    'VideoAltyazi.py': ['test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py', 'test_media_inputs_1.py', 'test_media_inputs_2.py', 'test_media_inputs_3.py', 'test_media_inputs_4.py', 'test_sub_to_srt_1.py','test_sub_to_srt_2.py','test_sub_to_srt_3.py','test_sub_to_srt_4.py','test_sub_to_srt_5.py'],
    'MedyaDisAktarim.py': ['test_hidden_mkv.py', 'test_media_export_1.py', 'test_media_export_2.py', 'test_media_export_3.py', 'test_media_export_4.py', 'test_media_export_5.py', 'test_mkv_tracks_1.py', 'test_mkv_tracks_2.py', 'test_mkv_tracks_3.py', 'test_mkv_tracks_4.py', 'test_safety_and_zip_1.py', 'test_safety_and_zip_2.py', 'test_safety_and_zip_3.py', 'test_safety_and_zip_4.py', 'test_safety_and_zip_5.py', 'test_safety_and_zip_6.py', 'test_safety_and_zip_7.py', 'test_safety_and_zip_8.py'],
    'MKVDisAktarimEkrani.py': ['test_mkv_workflow.py','test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py', 'test_media_export_1.py', 'test_media_export_2.py', 'test_media_export_3.py', 'test_media_export_4.py', 'test_media_export_5.py', 'test_mkv_tracks_1.py', 'test_mkv_tracks_2.py', 'test_mkv_tracks_3.py', 'test_mkv_tracks_4.py'],
    'PanelWidgets.py': ['test_compact_format_menu_1.py', 'test_compact_format_menu_2.py', 'test_compact_format_menu_3.py', 'test_compact_format_menu_4.py', 'test_compact_format_menu_5.py', 'test_embedded_panels_1.py', 'test_embedded_panels_2.py', 'test_embedded_panels_3.py', 'test_embedded_panels_4.py', 'test_inline_utilities.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'PosterEkrani.py': ['test_inline_utilities.py', 'test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py'],
    'StudioAraclari.py': ['test_overlap_suggestions.py','test_studio_workbench_1.py','test_studio_workbench_2.py','test_studio_workbench_3.py','test_encoding_and_speed.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_sub_to_srt_1.py','test_sub_to_srt_2.py','test_sub_to_srt_3.py','test_sub_to_srt_4.py','test_sub_to_srt_5.py', 'test_subtitle_position_tools_1.py', 'test_subtitle_position_tools_2.py', 'test_subtitle_position_tools_3.py', 'test_subtitle_position_tools_4.py'],
    'Profiller.py': ['test_engines_1.py', 'test_engines_2.py', 'test_engines_3.py', 'test_engines_4.py', 'test_inplace_archive_1.py', 'test_inplace_archive_2.py', 'test_inplace_archive_3.py', 'test_inplace_archive_4.py', 'test_inplace_archive_5.py', 'test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py', 'test_naming_usability_1.py', 'test_naming_usability_2.py', 'test_naming_usability_3.py', 'test_regressions_1.py', 'test_regressions_2.py', 'test_regressions_3.py', 'test_safety_and_zip_1.py', 'test_safety_and_zip_2.py', 'test_safety_and_zip_3.py', 'test_safety_and_zip_4.py', 'test_safety_and_zip_5.py', 'test_safety_and_zip_6.py', 'test_safety_and_zip_7.py', 'test_safety_and_zip_8.py'],
}

# These files already run in the mandatory isolated component CI step.
# Exclude them only when that step has been configured by the caller.
CI_COMPONENT_TESTS = frozenset((
    "test_media_component_discovery.py",
    "test_media_component_compatibility.py",
    "test_media_component_staging.py",
    "test_media_component_bundles.py",
    "test_media_component_local_import.py",
    "test_component_release_catalog.py",
    "test_lightweight_media_runtime.py",
    "test_official_media_install.py",
    "test_lightweight_build_contract.py",
    "test_media_build_pipeline_contract.py",
))

def main(full=False, exclude_component_ci=False):
    try:
        changed = [] if full else subprocess.check_output(
            ["git", "diff", "--name-only", "HEAD^1", "HEAD"],
            text=True, stderr=subprocess.DEVNULL,
        ).splitlines()
    except (OSError, subprocess.CalledProcessError):
        changed = []
    selected = set()
    safe = bool(changed)
    for path in changed:
        if path.startswith("tests/test_") and path.endswith(".py"):
            selected.add(path.rsplit("/", 1)[-1])
        elif path.startswith("uygulama/") and path.endswith(".py"):
            files = MAPPING.get(path.rsplit("/", 1)[-1])
            if files is None:
                safe = False
                break
            selected.update(files)
        elif path in (".github/workflows/windows.yml", "packaging/pr_tests.py"):
            selected.update(("test_recap_pronunciation.py",
                             "test_media_build_pipeline_contract.py",
                             "test_official_media_install.py",
                             "test_lightweight_build_contract.py"))
        else:
            safe = False
            break
    if not safe or not selected:
        print("Unknown/shared changes: running every regression file in a separate process.", flush=True)
        selected = {path.name for path in Path("tests").glob("test_*.py")}
        if not selected:
            raise RuntimeError("No regression test files found")
    selected = {part for file in selected for part in SLOW_SPLITS.get(file, (file,))}
    if exclude_component_ci and not full:
        selected.difference_update(CI_COMPONENT_TESTS)
        print("Already covered in dedicated CI:", sorted(CI_COMPONENT_TESTS), flush=True)
    print("Changed:", changed, "\\nFocused tests:", sorted(selected), flush=True)
    for filename in sorted(selected):
        try:
            code = subprocess.call([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", filename, "-v"], timeout=180)
        except subprocess.TimeoutExpired:
            print("TIMEOUT (180s): " + filename, flush=True)
            return 124
        if code:
            return code
    return 0

if __name__ == "__main__":
    sys.exit(main(full='--all' in sys.argv[1:],
                  exclude_component_ci='--exclude-component-ci' in sys.argv[1:]))
