"""Dual Studio regresyon grubu 3/5 (iki test, bagimsiz surec)."""
import unittest
from _dual_studio_cases import DualEditorTests

def load_tests(loader, tests, pattern):
    return unittest.TestSuite([
        DualEditorTests('test_second_write_failure_rolls_back_first_and_preserves_drafts'),
        DualEditorTests('test_same_file_cannot_be_opened_in_both_editors'),
    ])
