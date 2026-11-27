"""Isolated sub_to_srt regression group 4/5: 3 existing cases."""
import unittest
import _sub_to_srt_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SubEditorTests('test_existing_srt_destination_is_not_overwritten'),
        cases.SubEditorTests('test_two_text_sub_files_open_in_separate_columns'),
        cases.SubEditorTests('test_applied_working_copy_edits_are_not_silently_discarded_on_close'),
    ])
