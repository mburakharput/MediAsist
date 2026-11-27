"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _subtitle_destination_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SubtitleDestinationTests('test_reverse_existing_video_target_is_preserved'),
        cases.SubtitleDestinationTests('test_picker_routes_rar_through_safe_importer'),
    ])
