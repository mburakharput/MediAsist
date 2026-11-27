"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _pairing_controls_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.PairingTests('test_split_stretch_is_balanced_and_user_adjustable'),
        cases.PairingTests('test_mixed_folder_drop_opens_pairing_and_preserves_originals'),
    ])
