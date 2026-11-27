"""safety_and_zip regression group 5/8; isolated module."""
import unittest
import _safety_and_zip_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SafetyTests("test_repaired_subtitle_can_be_opened_in_studio"),
        cases.SafetyTests("test_all_srt_readers_accept_utf16_and_turkish_legacy"),
        cases.SafetyTests("test_poster_backup_tamper_does_not_modify_ini"),
        cases.SafetyTests("test_word_partial_results_survive_later_file_failure"),
    ])
