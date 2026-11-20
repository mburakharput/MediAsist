"""sub_to_srt regression group 3/6 (isolated discovery)."""
import unittest
import _sub_to_srt_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.TextSubTests("test_working_copy_is_separate_and_source_bytes_are_preserved"),
    ])
