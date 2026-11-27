"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _inplace_archive_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.InPlaceArchiveTests('test_move_failure_restores_files_and_original_directory'),
        cases.InPlaceArchiveTests('test_cancel_before_start_does_not_rename_or_move'),
        cases.InPlaceArchiveTests('test_jobs_cannot_escape_selected_series_folder'),
    ])
