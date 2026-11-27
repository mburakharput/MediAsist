"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _symbols_and_colors_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SymbolAndColorTests('test_punctuation_belongs_to_marks_only'),
        cases.SymbolAndColorTests('test_every_color_supports_all_font_styles_without_changing_other_words'),
    ])
