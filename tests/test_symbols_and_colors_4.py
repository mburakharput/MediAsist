"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _symbols_and_colors_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SymbolAndColorUITests('test_unicode_cursor_does_not_split_emoji_when_inserting_symbol'),
        cases.SymbolAndColorUITests('test_custom_color_cancel_leaves_source_unchanged'),
    ])
