"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _ass_preview_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.AssExportTests('test_nested_colors_restore_the_outer_color'),
        cases.AssExportTests('test_invalid_geometry_fade_and_font_injection_are_rejected'),
        cases.AssExportTests('test_unsupported_text_never_silently_disappears'),
    ])
