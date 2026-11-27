"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _studio_advanced_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.StudioAndLayoutTests('test_editor_minimum_size_prevents_table_overlap'),
        cases.StudioAndLayoutTests('test_proofing_is_inside_shared_studio_workspace'),
    ])
