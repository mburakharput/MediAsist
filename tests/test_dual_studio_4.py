"""Dual Studio regression 4/10: isolated from other Qt cases."""
import unittest
from _dual_studio_cases import DualEditorTests


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([DualEditorTests("test_external_change_stops_batch_before_first_write")])
