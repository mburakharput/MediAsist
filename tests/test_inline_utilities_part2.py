"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import test_inline_utilities as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.InlineUtilityTests('test_components_is_inline_refresh_and_back'),
        cases.InlineUtilityTests('test_analysis_explains_preview_and_pressed_color'),
    ])
