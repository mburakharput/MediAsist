"""rar regression group 3/4; isolated module."""
import unittest
import _rar_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.RarTests("test_picker_includes_rar"),
        cases.RarTests("test_staging_cleanup_removes_only_unreferenced_imports"),
        cases.RarTests("test_mkv_archive_target_uses_archive_name_and_member_path"),
        cases.RarTests("test_imported_mkv_output_replaces_staging_copy_beside_archive"),
    ])
