"""studio_advanced regression group 3/4; isolated module."""
import unittest
import _studio_advanced_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.StudioAndLayoutTests("test_preview_cancel_apply_undo_redo"),
        cases.StudioAndLayoutTests("test_pending_edit_cancel_then_commit_on_row_change"),
        cases.StudioAndLayoutTests("test_new_edit_clears_redo_and_autosaves_source"),
        cases.StudioAndLayoutTests("test_editor_minimum_size_prevents_table_overlap"),
        cases.StudioAndLayoutTests("test_proofing_is_inside_shared_studio_workspace"),
    ])
