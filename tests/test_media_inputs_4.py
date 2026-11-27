"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _media_inputs_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.MediaUITests('test_bulk_edit_changes_only_edited_fields_on_checked_rows'),
        cases.MediaUITests('test_checkboxes_suffice_without_separate_row_selection'),
    ])
