"""reference_composition regression group 3/4 (isolated discovery)."""
import unittest
import _reference_composition_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ReferenceCompositionTests("test_ctrl_z_and_redo_use_committed_format_history"),
        cases.ReferenceCompositionTests("test_ctrl_z_keeps_normal_pending_text_undo"),
        cases.ReferenceCompositionTests("test_dual_preview_shrinks_to_viewport_and_menus_have_no_heading_gap"),
    ])
