"""Dual Studio regression 9/10: isolated from other Qt cases."""
import unittest
from _dual_studio_cases import DualEditorTests


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([DualEditorTests("test_import_carries_explicit_right_editor_to_async_router")])
