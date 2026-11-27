"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _inplace_archive_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.InPlaceArchiveUITests('test_real_archive_control_plans_under_original_parent_and_keeps_filename'),
    ])
