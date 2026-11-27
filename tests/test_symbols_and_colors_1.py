"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _symbols_and_colors_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SymbolAndColorTests('test_cleanup_actions_are_in_their_related_groups'),
        cases.SymbolAndColorTests('test_note_names_and_old_aliases'),
    ])
