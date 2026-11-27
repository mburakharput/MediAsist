"""engines regression group 1/4; isolated module."""
import unittest
import _engines_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ProfilesTest("test_series_special_and_years"),
        cases.ProfilesTest("test_movie_order_omission"),
        cases.ProfilesTest("test_invalid_components"),
        cases.ProfilesTest("test_multi_episode_and_separate_codes"),
        cases.ProfilesTest("test_folder_templates"),
    ])
