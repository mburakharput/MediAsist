"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _ass_preview_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.AssExportTests('test_rich_text_and_alignment_export_without_mutating_srt'),
        cases.AssExportTests('test_explicit_alignment_replaces_existing_and_motion_uses_ass_coordinates'),
        cases.AssExportTests('test_selected_row_effects_do_not_change_other_rows'),
    ])
