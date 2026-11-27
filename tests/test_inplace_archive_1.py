"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _inplace_archive_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.InPlaceArchiveTests('test_directory_is_renamed_and_seasons_created_inside_it'),
        cases.InPlaceArchiveTests('test_undo_restores_original_directory_and_files'),
        cases.InPlaceArchiveTests('test_existing_target_directory_is_never_merged_or_overwritten'),
    ])
