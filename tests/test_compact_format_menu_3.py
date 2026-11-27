"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _compact_format_menu_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.CompactFormatTests('test_escape_closes_without_applying'),
        cases.WorkspaceSpaceTests('test_navigation_uses_top_space_and_stop_remains_available'),
    ])
