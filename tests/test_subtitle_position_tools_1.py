"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _subtitle_position_tools_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.PositionTests('test_all_nine_positions_preserve_text_and_markup'),
        cases.PositionTests('test_replace_remove_and_repeat_do_not_accumulate_codes'),
        cases.PositionTests('test_old_double_backslash_label_works_but_is_never_displayed'),
    ])
