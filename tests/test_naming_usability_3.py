"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _naming_usability_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ToolbarTests('test_filling_is_selected_missing_only'),
        cases.ToolbarTests('test_year_lookup_corrects_each_existing_season_without_changing_series_span'),
        cases.ToolbarTests('test_invalid_override_does_not_partially_change_rows'),
    ])
