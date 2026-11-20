"""safety_and_zip regression group 4/8; isolated module."""
import unittest
import _safety_and_zip_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SafetyTests("test_mkv_logging_failure_cannot_skip_restore"),
        cases.SafetyTests("test_successful_mkv_keeps_original_backup"),
        cases.SafetyTests("test_cache_malformed_shapes_ignored"),
        cases.SafetyTests("test_bad_episode_does_not_abort_inventory"),
        cases.SafetyTests("test_different_series_not_duplicate_episode"),
    ])
