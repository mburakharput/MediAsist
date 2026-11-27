"""rar regression group 1/4; isolated module."""
import unittest
import _rar_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.RarTests("test_real_rar_extract_preserves_original_and_content"),
        cases.RarTests("test_solid_rar"),
        cases.RarTests("test_multipart_normalizes_deduplicates_and_verifies"),
        cases.RarTests("test_missing_first_volume_explained"),
        cases.RarTests("test_old_volume_normalization"),
    ])
