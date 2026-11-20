"""sub_to_srt regression group 5/6 (isolated discovery)."""
import unittest
import _sub_to_srt_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SubEditorTests("test_two_text_sub_files_open_in_separate_columns"),
        cases.SubEditorTests("test_applied_working_copy_edits_are_not_silently_discarded_on_close"),
        cases.SubEditorTests("test_matching_video_fps_is_used_automatically_before_sub_header"),
    ])
