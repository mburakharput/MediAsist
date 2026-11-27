"""Dual Studio regresyon grubu 4/5 (iki test, bagimsiz surec)."""
import unittest
from _dual_studio_cases import DualEditorTests

def load_tests(loader, tests, pattern):
    return unittest.TestSuite([
        DualEditorTests('test_hiding_second_column_preserves_unsaved_draft'),
        DualEditorTests('test_proofing_uses_only_its_own_column_file'),
    ])
