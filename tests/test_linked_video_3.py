"""linked_video regression group 3/5; isolated module."""
import unittest
import _linked_video_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.PreviewRoutingTests("test_collapsed_header_is_the_only_preview_button"),
        cases.PreviewRoutingTests("test_preview_uses_matching_video_without_opening_picker"),
        cases.PreviewRoutingTests("test_only_video_import_opens_embedded_inspection_in_requested_editor"),
        cases.PreviewRoutingTests("test_collapsing_keeps_loaded_path_for_reopening"),
        cases.PreviewRoutingTests("test_timeline_click_seeks_without_dragging_and_buttons_are_compact"),
    ])
