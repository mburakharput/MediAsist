"""Dual Studio regression 8/10: isolated from other Qt cases."""
import unittest
from _dual_studio_cases import DualEditorTests


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([DualEditorTests("test_proofing_uses_only_its_own_column_file")])
