"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _compact_format_menu_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.CompactFormatTests('test_click_applies_only_selected_editor_text_and_closes'),
        cases.CompactFormatTests('test_position_grid_keeps_multiple_table_rows_selected'),
    ])
