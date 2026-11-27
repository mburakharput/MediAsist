"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _regressions_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.NamingRegressions('test_frozen_resources_and_user_state_are_separate'),
        cases.NamingRegressions('test_episode_without_season_and_explicit_season'),
        cases.NamingRegressions('test_codec_channels_and_publisher_roundtrip'),
    ])
