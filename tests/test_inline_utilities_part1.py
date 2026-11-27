"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import test_inline_utilities as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.InlineUtilityTests('test_settings_is_inline_cancel_does_not_save'),
        cases.InlineUtilityTests('test_settings_saves_explicitly_and_reopening_does_not_grow_stack'),
    ])
