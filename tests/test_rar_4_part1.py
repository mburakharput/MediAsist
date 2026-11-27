"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _rar_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.RarUITests('test_rar_naming_stays_in_its_page'),
        cases.RarUITests('test_rar_archive_generates_series_folder'),
        cases.RarUITests('test_rar_subtitles_list_in_studio'),
    ])
