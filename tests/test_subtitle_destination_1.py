"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _subtitle_destination_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SubtitleDestinationTests('test_subtitle_moves_beside_video_with_language_tags'),
        cases.SubtitleDestinationTests('test_zip_subtitle_survives_cleanup_until_applied'),
    ])
