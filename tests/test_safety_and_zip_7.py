"""safety_and_zip regression group 7/8; isolated module."""
import unittest
import _safety_and_zip_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntakeUITests("test_studio_lists_folder_and_zip_subtitles_without_word"),
        cases.IntakeUITests("test_subtitles_only_zip_routes_from_naming_to_studio"),
        cases.IntakeUITests("test_mkv_drop_lists_files_even_when_tool_missing"),
        cases.IntakeUITests("test_miniseries_plan_names_and_year_folder"),
        cases.IntakeUITests("test_naming_zip_stays_in_naming_and_publishes_beside_zip"),
    ])
