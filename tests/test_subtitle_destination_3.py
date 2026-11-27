"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _subtitle_destination_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SubtitleDestinationTests('test_reverse_renames_video_and_moves_subtitle_without_language_in_video_name'),
        cases.SubtitleDestinationTests('test_reverse_multiple_subtitles_for_one_video_are_blocked'),
    ])
