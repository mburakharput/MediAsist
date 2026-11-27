"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _naming_usability_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.DateTests('test_seasons_have_individual_years_and_specials'),
        cases.DateTests('test_show_span_never_used_for_seasons'),
        cases.DateTests('test_episode_service_failure_preserves_valid_dates'),
    ])
