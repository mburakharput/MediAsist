"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _rar_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.RarUITests('test_rar_media_list_in_mkv'),
        cases.RarUITests('test_multiple_rars_list_each_episode_in_naming'),
    ])
