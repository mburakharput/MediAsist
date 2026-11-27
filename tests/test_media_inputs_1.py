"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _media_inputs_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.DiscoveryTests('test_nested_files_deduplicate_parent_child_and_direct_inputs'),
        cases.DiscoveryTests('test_flat_scan_and_temporary_outputs_excluded'),
    ])
