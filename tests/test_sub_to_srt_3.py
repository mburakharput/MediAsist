"""Isolated sub_to_srt regression group 3/5: 3 existing cases."""
import unittest
import _sub_to_srt_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.TextSubTests('test_working_copy_is_separate_and_source_bytes_are_preserved'),
        cases.SubEditorTests('test_added_sub_opens_editable_copy_and_exports_persistent_srt'),
        cases.SubEditorTests('test_fps_prompt_cancel_does_not_modify_sub_or_open_wrong_file'),
    ])
