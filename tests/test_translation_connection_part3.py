"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import test_translation_connection as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ConnectionUITests('test_embedded_cancel_returns_to_studio_and_clears_draft'),
        cases.ConnectionUITests('test_dual_mode_has_one_visible_connection_button'),
    ])
