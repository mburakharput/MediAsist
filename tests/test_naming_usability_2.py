"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _naming_usability_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.TitleTests('test_metadata_is_cleaned_without_mutating_lookup_title'),
        cases.TitleTests('test_path_templates_remain_strict'),
        cases.ToolbarTests('test_shared_toolbar_and_single_mkv_import'),
    ])
