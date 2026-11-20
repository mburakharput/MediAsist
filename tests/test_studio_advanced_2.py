"""studio_advanced regression group 2/4; isolated module."""
import unittest
import _studio_advanced_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.TransformationTests("test_structural_replacements_rejected"),
        cases.TransformationTests("test_insert_gap_boundaries_and_diffs"),
        cases.TransformationTests("test_time_limit_and_types"),
    ])
