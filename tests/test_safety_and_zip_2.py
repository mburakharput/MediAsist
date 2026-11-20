"""safety_and_zip regression group 2/8; isolated module."""
import unittest
import _safety_and_zip_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ZipTests("test_single_series_requests_once_for_multiple_episodes"),
        cases.ZipTests("test_ambiguous_identity_never_guessed"),
        cases.ZipTests("test_documentary_running_and_animation_classification"),
        cases.ZipTests("test_numeric_episode_uses_zip_series_name"),
    ])
