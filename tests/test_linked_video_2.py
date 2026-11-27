"""linked_video regression group 2/5; isolated module."""
import unittest
import _linked_video_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.MatchingTests("test_failed_extraction_cleans_private_cache"),
        cases.MatchingTests("test_technical_info_is_concise_and_tolerates_missing_fields"),
    ])
