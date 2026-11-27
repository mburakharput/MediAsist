"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _safety_and_zip_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntakeUITests('test_miniseries_plan_names_and_year_folder'),
        cases.IntakeUITests('test_naming_zip_stays_in_naming_and_publishes_beside_zip'),
    ])
