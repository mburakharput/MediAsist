"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _media_inputs_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.DiscoveryTests('test_cancellation_and_missing_inputs_reported'),
        cases.MediaUITests('test_folder_drop_nested_and_repeat_does_not_duplicate'),
    ])
