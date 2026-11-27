"""Isolated studio_workbench regression group 2/3: 3 existing cases."""
import unittest
import _studio_workbench_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.WorkbenchTests('test_collapsing_secondary_tools_preserves_draft_and_effect_settings'),
        cases.WorkbenchTests('test_narrow_and_wide_layout_keep_selection_and_editor'),
        cases.WorkbenchTests('test_two_columns_keep_independent_tools_and_drafts'),
    ])
