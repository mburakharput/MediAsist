"""reference_composition regression group 1/4 (isolated discovery)."""
import unittest
import _reference_composition_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ReferenceCompositionTests("test_reference_geometry_and_all_three_disclosures"),
        cases.ReferenceCompositionTests("test_transport_actions_keep_video_capture_and_speed"),
        cases.ReferenceCompositionTests("test_narrow_file_bar_reflows_and_draft_survives"),
    ])
