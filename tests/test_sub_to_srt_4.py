"""sub_to_srt regression group 4/6 (isolated discovery)."""
import unittest
import _sub_to_srt_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SubEditorTests("test_added_sub_opens_editable_copy_and_exports_persistent_srt"),
        cases.SubEditorTests("test_fps_prompt_cancel_does_not_modify_sub_or_open_wrong_file"),
        cases.SubEditorTests("test_existing_srt_destination_is_not_overwritten"),
    ])
