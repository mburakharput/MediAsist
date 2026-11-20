"""Dual Studio regression 2/10: isolated from other Qt cases."""
import unittest
from _dual_studio_cases import DualEditorTests


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([DualEditorTests("test_both_drafts_save_and_independent_undo_is_kept")])
