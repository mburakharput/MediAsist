"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _regressions_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ArchiveRegressions('test_installation_page_is_accessible_without_starting_word'),
        cases.ArchiveRegressions('test_saved_archive_root_is_cleaned_and_preserved'),
        cases.ArchiveRegressions('test_sibling_target_cancel_collision_and_success_cleanup'),
    ])
