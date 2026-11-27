"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _media_export_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ExportSafetyTests('test_clip_rejects_invalid_and_out_of_bounds_times'),
        cases.ExportSafetyTests('test_clip_passes_only_selected_interval_to_transcoder'),
        cases.ExportMenuTests('test_top_menus_keep_existing_cleaning_and_add_export_merge_clip'),
    ])
