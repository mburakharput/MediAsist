"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _subtitle_position_tools_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.StudioSelectionTests('test_editor_selection_applies_only_to_selected_text'),
        cases.StudioSelectionTests('test_table_click_clears_previous_editor_selection'),
        cases.PageNoticeTests('test_navigation_removes_previous_page_notice'),
    ])
