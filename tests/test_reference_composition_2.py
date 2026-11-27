"""Isolated reference_composition regression group 2/5: 2 existing cases."""
import unittest
import _reference_composition_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ReferenceCompositionTests('test_narrow_file_bar_reflows_and_draft_survives'),
        cases.ReferenceCompositionTests('test_blank_row_buttons_are_next_to_format_controls_and_preserve_source'),
    ])
