"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _subtitle_position_tools_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.StudioSelectionTests('test_group_headings_are_not_actions_and_cannot_be_selected'),
        cases.StudioSelectionTests('test_click_table_row_and_choose_action_without_text_selection'),
        cases.StudioSelectionTests('test_multiple_rows_and_following_actions_keep_selection'),
    ])
