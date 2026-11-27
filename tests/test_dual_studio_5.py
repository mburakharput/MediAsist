"""Dual Studio regresyon grubu 5/5 (iki test, bagimsiz surec)."""
import unittest
from _dual_studio_cases import DualEditorTests

def load_tests(loader, tests, pattern):
    return unittest.TestSuite([
        DualEditorTests('test_import_carries_explicit_right_editor_to_async_router'),
        DualEditorTests('test_close_cannot_drop_right_editor_draft'),
    ])
