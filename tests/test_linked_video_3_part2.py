"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _linked_video_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.PreviewRoutingTests('test_collapsing_keeps_loaded_path_for_reopening'),
        cases.PreviewRoutingTests('test_timeline_click_seeks_without_dragging_and_buttons_are_compact'),
    ])
