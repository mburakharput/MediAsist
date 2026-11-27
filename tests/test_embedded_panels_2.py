"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _embedded_panels_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.EmbeddedPanels('test_real_form_is_embedded_and_cancel_restores_workspace'),
        cases.EmbeddedPanels('test_inline_question_requires_explicit_choice'),
    ])
