"""safety_and_zip regression group 6/8; isolated module."""
import unittest
import _safety_and_zip_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.JournalTests("test_verified_undo_and_modified_file_guard"),
        cases.JournalTests("test_unhashed_old_journal_not_auto_reversed"),
        cases.JournalTests("test_windows_recovery_fallback_without_hardlink"),
    ])
