"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _regressions_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.NamingRegressions('test_single_year_folder_needs_no_season_dates'),
        cases.NamingRegressions('test_dates_do_not_invent_missing_or_ongoing_end'),
        cases.ArchiveRegressions('test_missing_media_tools_have_actionable_status'),
    ])
