"""engines regression group 4/4; isolated module."""
import unittest
import _engines_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ProfilesTest("test_archive_analysis_finds_missing_aired_episode_and_uses_cache"),
        cases.ProfilesTest("test_archive_analysis_requires_and_remembers_ambiguous_show_choice"),
    ])
