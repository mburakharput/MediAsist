"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _embedded_panels_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.EmbeddedPanels('test_sidebar_update_at_bottom_below_settings_and_version'),
        cases.EmbeddedPanels('test_only_sidebar_update_control_and_no_redundant_footer'),
    ])
