"""studio_advanced regression group 1/4; isolated module."""
import unittest
import _studio_advanced_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.TransformationTests("test_two_points_and_no_mutation"),
        cases.TransformationTests("test_bad_anchors_and_negative_output"),
        cases.TransformationTests("test_fps_ratio_and_fractional_input"),
        cases.TransformationTests("test_line_wrap_keeps_words_speakers_and_markup"),
        cases.TransformationTests("test_replace_scope_word_boundaries_and_literal_replacement"),
    ])
