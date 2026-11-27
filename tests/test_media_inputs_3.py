"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _media_inputs_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.MediaUITests('test_both_add_buttons_use_mixed_picker'),
        cases.MediaUITests('test_picker_can_select_file_and_folder_together'),
    ])
