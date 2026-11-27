"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _integrated_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntegratedUITests('test_same_year_lookup_exposes_candidates_and_selected_id_skips_search'),
        cases.IntegratedUITests('test_analysis_uses_edited_year_and_prefers_series_start'),
        cases.IntegratedUITests('test_explicit_year_selects_correct_show_and_never_ignores_year'),
    ])
