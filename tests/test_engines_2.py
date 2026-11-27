"""engines regression group 2/4; isolated module."""
import unittest
import _engines_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ProfilesTest("test_folder_layers_can_be_selected_independently"),
        cases.ProfilesTest("test_technical_fields_and_year"),
        cases.ProfilesTest("test_collision_no_changes"),
        cases.ProfilesTest("test_move_and_journal"),
        cases.ProfilesTest("test_cross_volume_move_copies_verifies_and_removes_source"),
    ])
