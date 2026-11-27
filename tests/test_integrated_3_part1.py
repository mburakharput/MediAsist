"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import _integrated_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntegratedUITests('test_analyze_starts_immediately_with_visible_commands'),
        cases.IntegratedUITests('test_ambiguous_show_keeps_titles_and_reads_technical_fields'),
        cases.IntegratedUITests('test_overview_removed_and_startup_is_naming'),
    ])
