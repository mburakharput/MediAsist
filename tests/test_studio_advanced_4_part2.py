"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _studio_advanced_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.StudioAndLayoutTests('test_many_videos_scroll_to_last_and_preserve_position'),
        cases.StudioAndLayoutTests('test_components_dialog_keeps_reordering_and_all_tools_visible'),
    ])
