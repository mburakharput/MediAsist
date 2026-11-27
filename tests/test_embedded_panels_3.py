"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _embedded_panels_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.EmbeddedPanels('test_nested_form_restores_parent_without_leaking_pages'),
        cases.EmbeddedPanels('test_notice_does_not_open_window_or_switch_workspace'),
    ])
