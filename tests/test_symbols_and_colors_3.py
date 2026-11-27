"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _symbols_and_colors_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SymbolAndColorUITests('test_symbol_inserts_at_cursor_instead_of_replacing_table_row'),
        cases.SymbolAndColorUITests('test_custom_color_combines_bold_italic_on_selected_words'),
    ])
