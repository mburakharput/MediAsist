"""linked_video regression group 4/5; isolated module."""
import unittest
import _linked_video_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.PreviewRoutingTests("test_embedded_track_switch_opens_the_selected_track"),
        cases.PreviewRoutingTests("test_right_click_subtitle_menu_selects_track_without_seeking"),
        cases.PreviewRoutingTests("test_right_click_audio_switch_uses_native_track_without_seeking"),
        cases.PreviewRoutingTests("test_switching_working_copies_does_not_force_a_second_column"),
    ])
