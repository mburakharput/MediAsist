"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _inplace_archive_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.InPlaceArchiveTests('test_cancel_during_moves_restores_original_paths'),
        cases.InPlaceArchiveTests('test_changed_target_is_not_moved_back_on_failure'),
        cases.InPlaceArchiveTests('test_undo_refuses_original_name_collision'),
    ])
