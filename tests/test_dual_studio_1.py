"""Dual Studio regresyon grubu 1/5 (iki test, bagimsiz surec)."""
import unittest
from _dual_studio_cases import DualEditorTests

def load_tests(loader, tests, pattern):
    return unittest.TestSuite([
        DualEditorTests('test_two_files_open_in_independent_columns_automatically'),
        DualEditorTests('test_both_drafts_save_and_independent_undo_is_kept'),
    ])
