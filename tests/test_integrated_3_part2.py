"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _integrated_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntegratedUITests('test_saved_archive_root_auto_scans_once_per_session'),
        cases.IntegratedUITests('test_same_year_candidates_choose_once_for_all_episodes'),
    ])
