"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import test_translation_connection as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ConnectionUITests('test_keep_and_forget_only_change_window_session'),
        cases.ConnectionUITests('test_invalid_key_stays_in_form_without_accepting'),
    ])
