"""reference_composition regression group 2/4 (isolated discovery)."""
import unittest
import _reference_composition_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ReferenceCompositionTests("test_blank_row_buttons_are_next_to_format_controls_and_preserve_source"),
        cases.ReferenceCompositionTests("test_resize_keeps_all_main_page_columns_and_editor_positions"),
        cases.ReferenceCompositionTests("test_editor_actions_align_with_format_and_insert_buttons"),
    ])
