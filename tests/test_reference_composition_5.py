"""Isolated reference_composition regression group 5/5: 2 existing cases."""
import unittest
import _reference_composition_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ReferenceCompositionTests('test_dual_preview_shrinks_to_viewport_and_menus_have_no_heading_gap'),
        cases.ReferenceCompositionTests('test_warning_icon_replaces_status_column_without_changing_subtitles'),
    ])
