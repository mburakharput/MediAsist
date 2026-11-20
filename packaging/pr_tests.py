"""Run focused PR tests; unknown/shared changes conservatively run all tests."""
import subprocess
import sys
from pathlib import Path

MAPPING = {
    'MedyaBilesenResmi.py': ['test_official_media_install.py', 'test_media_build_pipeline_contract.py', 'test_lightweight_media_runtime.py'],
    'MedyaBilesenKurulumu.py': ['test_media_component_staging.py', 'test_media_component_local_import.py', 'test_official_media_install.py'],
    'MedyaBilesenUyumlulugu.py': ['test_media_component_compatibility.py', 'test_official_media_install.py'],
    'MedyaBilesenleri.py': ['test_media_component_discovery.py', 'test_lightweight_media_runtime.py'],
    'MedyaBilesenPinleri.py': ['test_lightweight_build_contract.py', 'test_media_component_local_import.py', 'test_official_media_install.py'],
    'MedyaBilesenDagitim.py': ['test_component_release_catalog.py', 'test_media_build_pipeline_contract.py'],
    'MedyaBilesenGorunum.py': ['test_media_component_discovery.py', 'test_official_media_install.py'],
    'BilesenYollari.py': ['test_lightweight_media_runtime.py', 'test_official_media_install.py'],

    'AltyaziCeviriBaglantisi.py': ['test_translation_connection.py','test_reference_composition_1.py', 'test_reference_composition_2.py', 'test_reference_composition_3.py', 'test_reference_composition_4.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py', 'test_dual_studio_6.py', 'test_dual_studio_7.py', 'test_dual_studio_8.py', 'test_dual_studio_9.py', 'test_dual_studio_10.py'],
    'OrtakStudioAraclari.py': ['test_reference_composition_1.py', 'test_reference_composition_2.py', 'test_reference_composition_3.py', 'test_reference_composition_4.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py', 'test_dual_studio_6.py', 'test_dual_studio_7.py', 'test_dual_studio_8.py', 'test_dual_studio_9.py', 'test_dual_studio_10.py','test_studio_workbench_1.py', 'test_studio_workbench_2.py', 'test_studio_workbench_3.py','test_compact_format_menu.py'],
    'ReferansYerlesim.py': ['test_translation_connection.py','test_reference_composition_1.py', 'test_reference_composition_2.py', 'test_reference_composition_3.py', 'test_reference_composition_4.py','test_subtitle_export_formats.py','test_studio_workbench_1.py', 'test_studio_workbench_2.py', 'test_studio_workbench_3.py','test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py', 'test_dual_studio_6.py', 'test_dual_studio_7.py', 'test_dual_studio_8.py', 'test_dual_studio_9.py', 'test_dual_studio_10.py','test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py','test_compact_format_menu.py','test_encoding_and_speed.py'],
    'ReferansSimgeleri.py': ['test_reference_icons.py','test_reference_composition_1.py', 'test_reference_composition_2.py', 'test_reference_composition_3.py', 'test_reference_composition_4.py','test_theme_paths.py'],
    'AltyaziDisAktar.py': ['test_subtitle_export_formats.py','test_subtitle_quick_format.py'],
    'GorselTema.py': ['test_theme_paths.py','test_compact_format_menu.py','test_studio_workbench_1.py', 'test_studio_workbench_2.py', 'test_studio_workbench_3.py','test_encoding_and_speed.py','test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'ProfilYerlesimi.py': ['test_naming_options_ux.py','test_naming_usability.py'],
    'AltyaziCakisma.py': ['test_overlap_suggestions.py','test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'StudioYerlesimi.py': ['test_studio_workbench_1.py', 'test_studio_workbench_2.py', 'test_studio_workbench_3.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py', 'test_dual_studio_6.py', 'test_dual_studio_7.py', 'test_dual_studio_8.py', 'test_dual_studio_9.py', 'test_dual_studio_10.py','test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py','test_ass_preview.py','test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'VideoHizi.py': ['test_encoding_and_speed.py','test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py'],
    'AltyaziKodlama.py': ['test_encoding_and_speed.py','test_subtitle_quick_format.py'],
    'AltyaziBicimIslemleri.py': ['test_symbols_and_colors.py','test_reference_composition_1.py', 'test_reference_composition_2.py', 'test_reference_composition_3.py', 'test_reference_composition_4.py','test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_subtitle_position_tools.py', 'test_subtitle_quick_format.py'],
    'AltyaziEsleme.py': ['test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py', 'test_pairing_controls.py', 'test_safety_and_zip_1.py', 'test_safety_and_zip_2.py', 'test_safety_and_zip_3.py', 'test_safety_and_zip_4.py', 'test_safety_and_zip_5.py', 'test_safety_and_zip_6.py', 'test_safety_and_zip_7.py', 'test_safety_and_zip_8.py', 'test_subtitle_destination.py'],
    'AltyaziEslemeEkrani.py': ['test_embedded_panels.py', 'test_media_inputs.py', 'test_pairing_controls.py', 'test_subtitle_destination.py'],
    'IceriAktarmaEkrani.py': ['test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py', 'test_media_inputs.py', 'test_pairing_controls.py', 'test_safety_and_zip_1.py', 'test_safety_and_zip_2.py', 'test_safety_and_zip_3.py', 'test_safety_and_zip_4.py', 'test_safety_and_zip_5.py', 'test_safety_and_zip_6.py', 'test_safety_and_zip_7.py', 'test_safety_and_zip_8.py'],
    'ModernModuller.py': ['test_official_media_install.py','test_media_component_discovery.py','test_history_search.py','test_archive_preview_ux.py','test_archive_controls.py', 'test_embedded_panels.py', 'test_inplace_archive.py', 'test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py', 'test_integrity_ui.py', 'test_media_inputs.py', 'test_missing_sources_ui.py', 'test_modern.py', 'test_naming_usability.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'AltyaziOncekiBolumKalibi.py': ['test_recap_pronunciation.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'AltyaziOncekiBolum.py': ['test_recap_pronunciation.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'ModernArayuz.py': ['test_symbols_and_colors.py','test_reference_composition_1.py', 'test_reference_composition_2.py', 'test_reference_composition_3.py', 'test_reference_composition_4.py','test_naming_options_ux.py','test_studio_workbench_1.py', 'test_studio_workbench_2.py', 'test_studio_workbench_3.py','test_encoding_and_speed.py','test_compact_format_menu.py', 'test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py', 'test_dual_studio_6.py', 'test_dual_studio_7.py', 'test_dual_studio_8.py', 'test_dual_studio_9.py', 'test_dual_studio_10.py', 'test_embedded_panels.py', 'test_modern.py', 'test_pairing_controls.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_sub_to_srt_1.py', 'test_sub_to_srt_2.py', 'test_sub_to_srt_3.py', 'test_sub_to_srt_4.py', 'test_sub_to_srt_5.py', 'test_sub_to_srt_6.py', 'test_subtitle_position_tools.py', 'test_theme_paths.py', 'test_update_sidebar_status.py'],
    'update_ui.py': ['test_embedded_panels.py', 'test_modern.py'],
    'release_updater.py': ['test_embedded_panels.py'],
    'CompactFormatMenu.py': ['test_symbols_and_colors.py','test_reference_composition_1.py', 'test_reference_composition_2.py', 'test_reference_composition_3.py', 'test_reference_composition_4.py','test_compact_format_menu.py', 'test_subtitle_position_tools.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'SubtitleRendu.py': ['test_ass_preview.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'VideoOnizleme.py': ['test_encoding_and_speed.py','test_ass_preview.py', 'test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py', 'test_live_preview.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_sub_to_srt_1.py', 'test_sub_to_srt_2.py', 'test_sub_to_srt_3.py', 'test_sub_to_srt_4.py', 'test_sub_to_srt_5.py', 'test_sub_to_srt_6.py'],
    'AssDisAktarim.py': ['test_ass_preview.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_subtitle_quick_format.py'],
    'YerindeArsiv.py': ['test_inplace_archive.py', 'test_regressions.py', 'test_safety_and_zip_1.py', 'test_safety_and_zip_2.py', 'test_safety_and_zip_3.py', 'test_safety_and_zip_4.py', 'test_safety_and_zip_5.py', 'test_safety_and_zip_6.py', 'test_safety_and_zip_7.py', 'test_safety_and_zip_8.py'],
    'SubMetin.py': ['test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_sub_to_srt_1.py', 'test_sub_to_srt_2.py', 'test_sub_to_srt_3.py', 'test_sub_to_srt_4.py', 'test_sub_to_srt_5.py', 'test_sub_to_srt_6.py', 'test_subtitle_quick_format.py'],
    'DualStudio.py': ['test_studio_workbench_1.py', 'test_studio_workbench_2.py', 'test_studio_workbench_3.py','test_encoding_and_speed.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py', 'test_dual_studio_6.py', 'test_dual_studio_7.py', 'test_dual_studio_8.py', 'test_dual_studio_9.py', 'test_dual_studio_10.py', 'test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py', 'test_sub_to_srt_1.py', 'test_sub_to_srt_2.py', 'test_sub_to_srt_3.py', 'test_sub_to_srt_4.py', 'test_sub_to_srt_5.py', 'test_sub_to_srt_6.py'],
    'VideoAltyazi.py': ['test_linked_video_1.py', 'test_linked_video_2.py', 'test_linked_video_3.py', 'test_linked_video_4.py', 'test_linked_video_5.py', 'test_media_inputs.py', 'test_sub_to_srt_1.py', 'test_sub_to_srt_2.py', 'test_sub_to_srt_3.py', 'test_sub_to_srt_4.py', 'test_sub_to_srt_5.py', 'test_sub_to_srt_6.py'],
    'MedyaDisAktarim.py': ['test_hidden_mkv.py', 'test_media_export.py', 'test_mkv_tracks.py', 'test_safety_and_zip_1.py', 'test_safety_and_zip_2.py', 'test_safety_and_zip_3.py', 'test_safety_and_zip_4.py', 'test_safety_and_zip_5.py', 'test_safety_and_zip_6.py', 'test_safety_and_zip_7.py', 'test_safety_and_zip_8.py'],
    'MKVDisAktarimEkrani.py': ['test_mkv_workflow.py','test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py', 'test_media_export.py', 'test_mkv_tracks.py'],
    'PanelWidgets.py': ['test_compact_format_menu.py', 'test_embedded_panels.py', 'test_inline_utilities.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py'],
    'PosterEkrani.py': ['test_inline_utilities.py', 'test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py'],
    'StudioAraclari.py': ['test_overlap_suggestions.py','test_studio_workbench_1.py', 'test_studio_workbench_2.py', 'test_studio_workbench_3.py','test_encoding_and_speed.py','test_dual_studio_1.py', 'test_dual_studio_2.py', 'test_dual_studio_3.py', 'test_dual_studio_4.py', 'test_dual_studio_5.py', 'test_dual_studio_6.py', 'test_dual_studio_7.py', 'test_dual_studio_8.py', 'test_dual_studio_9.py', 'test_dual_studio_10.py', 'test_studio_advanced_1.py', 'test_studio_advanced_2.py', 'test_studio_advanced_3.py', 'test_studio_advanced_4.py', 'test_sub_to_srt_1.py', 'test_sub_to_srt_2.py', 'test_sub_to_srt_3.py', 'test_sub_to_srt_4.py', 'test_sub_to_srt_5.py', 'test_sub_to_srt_6.py', 'test_subtitle_position_tools.py'],
    'Profiller.py': ['test_engines_1.py', 'test_engines_2.py', 'test_engines_3.py', 'test_engines_4.py', 'test_inplace_archive.py', 'test_integrated_1.py', 'test_integrated_2.py', 'test_integrated_3.py', 'test_integrated_4.py', 'test_integrated_5.py', 'test_naming_usability.py', 'test_regressions.py', 'test_safety_and_zip_1.py', 'test_safety_and_zip_2.py', 'test_safety_and_zip_3.py', 'test_safety_and_zip_4.py', 'test_safety_and_zip_5.py', 'test_safety_and_zip_6.py', 'test_safety_and_zip_7.py', 'test_safety_and_zip_8.py'],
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
    if exclude_component_ci and not full:
        selected.difference_update(CI_COMPONENT_TESTS)
        print("Already covered in dedicated CI:", sorted(CI_COMPONENT_TESTS), flush=True)
    print("Changed:", changed, "\\nFocused tests:", sorted(selected), flush=True)
    for filename in sorted(selected):
        code = subprocess.call([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", filename, "-v"])
        if code:
            return code
    return 0

if __name__ == "__main__":
    sys.exit(main(full='--all' in sys.argv[1:],
                  exclude_component_ci='--exclude-component-ci' in sys.argv[1:]))
