"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _linked_video_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.PreviewRoutingTests('test_collapsed_header_is_the_only_preview_button'),
        cases.PreviewRoutingTests('test_preview_uses_matching_video_without_opening_picker'),
        cases.PreviewRoutingTests('test_only_video_import_opens_embedded_inspection_in_requested_editor'),
    ])
