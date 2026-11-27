"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _embedded_panels_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.EmbeddedPanels('test_component_scan_ready_does_not_download_and_missing_requires_approval'),
        cases.EmbeddedPanels('test_component_scan_runs_off_the_ui_thread'),
        cases.EmbeddedPanels('test_template_choices_show_meaningful_preview_and_preserve_custom_text'),
    ])
