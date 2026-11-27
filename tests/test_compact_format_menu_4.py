"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _compact_format_menu_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.WorkspaceSpaceTests('test_brand_is_stacked_and_active_navigation_is_exclusive'),
        cases.WorkspaceSpaceTests('test_studio_has_one_import_button_and_short_descriptive_tabs'),
    ])
