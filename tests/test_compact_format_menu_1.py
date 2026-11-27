"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _compact_format_menu_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.CompactFormatTests('test_popup_is_hidden_until_requested_and_has_horizontal_categories'),
        cases.CompactFormatTests('test_popup_matches_trigger_width_and_has_no_close_cross'),
    ])
