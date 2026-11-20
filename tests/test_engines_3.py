"""engines regression group 3/4; isolated module."""
import unittest
import _engines_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ProfilesTest("test_cross_volume_move_rolls_back_if_later_job_fails"),
        cases.ProfilesTest("test_rollback"),
        cases.ProfilesTest("test_profile_persistence"),
        cases.ProfilesTest("test_companions_preserve_tags"),
        cases.ProfilesTest("test_archive_audit_reports_missing_orphan_and_matched_subtitles"),
    ])
