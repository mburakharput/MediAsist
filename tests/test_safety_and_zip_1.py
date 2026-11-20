"""safety_and_zip regression group 1/8; isolated module."""
import unittest
import _safety_and_zip_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ZipTests("test_zip_keeps_original_extracts_video_and_subtitles_only"),
        cases.ZipTests("test_traversal_drive_reserved_and_links_rejected"),
        cases.ZipTests("test_duplicate_windows_names_fail_closed"),
        cases.ZipTests("test_cancel_deletes_only_private_stage"),
        cases.ZipTests("test_broken_zip_does_not_hide_other_inputs"),
    ])
