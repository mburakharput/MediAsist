"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _pairing_controls_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.PairingTests('test_mixed_inputs_are_sorted_into_separate_areas'),
        cases.PairingTests('test_each_checkbox_updates_the_live_plan'),
    ])
