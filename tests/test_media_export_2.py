"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _media_export_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ExportSafetyTests('test_cancel_does_not_publish_output'),
        cases.ExportSafetyTests('test_source_change_aborts_publication'),
        cases.ExportSafetyTests('test_racing_destination_is_preserved'),
    ])
