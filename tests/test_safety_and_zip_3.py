"""safety_and_zip regression group 3/8; isolated module."""
import unittest
import _safety_and_zip_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SafetyTests("test_atomic_srt_failure_leaves_no_final_file"),
        cases.SafetyTests("test_output_never_overwrites_existing_file"),
        cases.SafetyTests("test_move_rollbacks_continue_when_all_journal_writes_fail"),
        cases.SafetyTests("test_mkv_target_race_preserves_third_party_and_source"),
        cases.SafetyTests("test_mkv_source_change_during_remux_stops"),
    ])
