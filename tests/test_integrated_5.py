"""integrated regression group 5/5; isolated module."""
import unittest
import _integrated_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.IntegratedUITests("test_mkv_controls_run_existing_engine"),
        cases.IntegratedUITests("test_recovery_native_preview_restore"),
    ])
