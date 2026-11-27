"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _inplace_archive_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.InPlaceArchiveTests('test_undo_refuses_modified_file_without_moving_anything'),
        cases.InPlaceArchiveTests('test_duplicate_source_is_rejected_before_rename'),
        cases.InPlaceArchiveTests('test_journal_cannot_be_written_inside_future_directory'),
    ])
