"""safety_and_zip regression group 8/8; isolated module."""
import unittest
import _safety_and_zip_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntakeUITests("test_archive_multiple_zips_stay_in_archive"),
        cases.IntakeUITests("test_movie_zip_uses_movie_profile_without_series_lookup"),
        cases.IntakeUITests("test_zip_add_buttons_use_mixed_file_picker_in_both_pages"),
        cases.IntakeUITests("test_last_window_geometry_is_saved"),
    ])
