"""Dual Studio regression 7/10: isolated from other Qt cases."""
import unittest
from _dual_studio_cases import DualEditorTests


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([DualEditorTests("test_hiding_second_column_preserves_unsaved_draft")])
