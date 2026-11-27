"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _media_export_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ExportSafetyTests('test_extract_publishes_new_file_and_never_changes_source'),
        cases.ExportSafetyTests('test_existing_output_is_never_overwritten'),
        cases.ExportSafetyTests('test_partial_output_is_removed_after_failure'),
    ])
