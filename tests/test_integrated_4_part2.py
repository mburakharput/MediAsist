"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _integrated_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntegratedUITests('test_analysis_uses_saved_optional_preferences'),
        cases.IntegratedUITests('test_review_native_decision_and_progress'),
    ])
