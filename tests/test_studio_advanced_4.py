"""studio_advanced regression group 4/4; isolated module."""
import unittest
import _studio_advanced_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.StudioAndLayoutTests("test_proofing_uses_already_added_srt"),
        cases.StudioAndLayoutTests("test_remove_input_keeps_source_file"),
        cases.StudioAndLayoutTests("test_remove_dirty_input_can_be_cancelled"),
        cases.StudioAndLayoutTests("test_many_videos_scroll_to_last_and_preserve_position"),
        cases.StudioAndLayoutTests("test_components_dialog_keeps_reordering_and_all_tools_visible"),
    ])
