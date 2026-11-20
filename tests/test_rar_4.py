"""rar regression group 4/4; isolated module."""
import unittest
import _rar_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.RarUITests("test_rar_naming_stays_in_its_page"),
        cases.RarUITests("test_rar_archive_generates_series_folder"),
        cases.RarUITests("test_rar_subtitles_list_in_studio"),
        cases.RarUITests("test_rar_media_list_in_mkv"),
        cases.RarUITests("test_multiple_rars_list_each_episode_in_naming"),
    ])
