"""sub_to_srt regression group 6/6 (isolated discovery)."""
import unittest
import _sub_to_srt_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SubEditorTests("test_variable_or_ambiguous_video_fps_is_not_guessed"),
        cases.SubEditorTests("test_unclear_video_fps_requires_choice_even_with_sub_header"),
    ])
