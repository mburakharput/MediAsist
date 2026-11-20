"""Dual Studio regression 6/10: isolated from other Qt cases."""
import unittest
from _dual_studio_cases import DualEditorTests


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([DualEditorTests("test_same_file_cannot_be_opened_in_both_editors")])
