"""rar regression group 2/4; isolated module."""
import unittest
import _rar_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.RarTests("test_bad_rar_does_not_hide_other_inputs"),
        cases.RarTests("test_unsafe_paths_links_passwords_and_duplicate_names_rejected"),
        cases.RarTests("test_cancel_cleans_private_stage"),
        cases.RarTests("test_missing_backend_has_actionable_message"),
        cases.RarTests("test_multiple_episode_archives_in_one_import"),
    ])
