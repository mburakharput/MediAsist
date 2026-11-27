"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _integrated_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntegratedUITests('test_distinct_archive_folder_only_and_naming_only'),
        cases.IntegratedUITests('test_archive_can_move_original_file_into_only_season_folder'),
        cases.IntegratedUITests('test_archive_layer_choices_apply_to_imported_files'),
    ])
