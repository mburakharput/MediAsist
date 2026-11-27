"""Slow-regression shard: original cases preserved exactly once."""
import unittest
import test_translation_connection as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ConnectionTests('test_key_is_not_in_repr_and_invalid_input_is_rejected'),
        cases.ConnectionUITests('test_provider_drafts_password_and_cancel_keep_previous_session'),
    ])
