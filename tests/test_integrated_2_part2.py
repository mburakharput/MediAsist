"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _integrated_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntegratedUITests('test_global_worker_chaining_and_stop'),
        cases.IntegratedUITests('test_drop_routes_to_correct_modern_menu'),
    ])
