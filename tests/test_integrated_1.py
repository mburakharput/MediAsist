"""integrated regression group 1/5; isolated module."""
import unittest
import _integrated_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.EngineAdapterTests("test_manual_edit_session_and_source_guard"),
        cases.EngineAdapterTests("test_word_adapter_completed_files_and_cancel"),
        cases.EngineAdapterTests("test_mkv_guard_and_engine_call"),
        cases.EngineAdapterTests("test_mkv_language_aliases_keep_verification_strict"),
        cases.EngineAdapterTests("test_backup_restore_no_overwrite"),
    ])
