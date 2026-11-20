"""integrated regression group 4/5; isolated module."""
import unittest
import _integrated_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntegratedUITests("test_same_year_lookup_exposes_candidates_and_selected_id_skips_search"),
        cases.IntegratedUITests("test_analysis_uses_edited_year_and_prefers_series_start"),
        cases.IntegratedUITests("test_explicit_year_selects_correct_show_and_never_ignores_year"),
        cases.IntegratedUITests("test_analysis_uses_saved_optional_preferences"),
        cases.IntegratedUITests("test_review_native_decision_and_progress"),
    ])
