"""Dual Studio regression 5/10: isolated from other Qt cases."""
import unittest
from _dual_studio_cases import DualEditorTests


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([DualEditorTests("test_second_write_failure_rolls_back_first_and_preserves_drafts")])
