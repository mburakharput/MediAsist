"""Dual Studio regresyon grubu 2/5 (iki test, bagimsiz surec)."""
import unittest
from _dual_studio_cases import DualEditorTests

def load_tests(loader, tests, pattern):
    return unittest.TestSuite([
        DualEditorTests('test_format_actions_never_touch_other_editor'),
        DualEditorTests('test_external_change_stops_batch_before_first_write'),
    ])
