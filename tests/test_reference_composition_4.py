"""Isolated reference_composition regression group 4/5: 2 existing cases."""
import unittest
import _reference_composition_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ReferenceCompositionTests('test_ctrl_z_and_redo_use_committed_format_history'),
        cases.ReferenceCompositionTests('test_ctrl_z_keeps_normal_pending_text_undo'),
    ])
