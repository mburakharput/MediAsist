"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _pairing_controls_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.PairingTests('test_independent_suffix_switches'),
        cases.PairingTests('test_legacy_plan_default_and_separate_forced_sdh'),
    ])
