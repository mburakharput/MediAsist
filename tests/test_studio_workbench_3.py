"""Isolated studio_workbench regression group 3/3: 3 existing cases."""
import unittest
import _studio_workbench_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.WorkbenchTests('test_selected_words_are_formatted_without_changing_rest_of_line'),
        cases.WorkbenchTests('test_clicking_row_seeks_to_start_without_editing_subtitle'),
        cases.WorkbenchTests('test_cancelled_row_change_keeps_draft_and_does_not_seek'),
    ])
