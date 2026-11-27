"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _compact_format_menu_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.WorkspaceSpaceTests('test_naming_toolbar_balances_columns_without_overlap'),
        cases.WorkspaceSpaceTests('test_profile_picker_is_read_only_and_creation_preserves_existing_names'),
    ])
