"""reference_composition regression group 4/4 (isolated discovery)."""
import unittest
import _reference_composition_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ReferenceCompositionTests("test_warning_icon_replaces_status_column_without_changing_subtitles"),
    ])
