"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _studio_advanced_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.StudioAndLayoutTests('test_proofing_uses_already_added_srt'),
        cases.StudioAndLayoutTests('test_remove_input_keeps_source_file'),
        cases.StudioAndLayoutTests('test_remove_dirty_input_can_be_cancelled'),
    ])
