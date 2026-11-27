"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _mkv_tracks_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.TrackTests('test_select_audio_and_subtitles'),
        cases.TrackTests('test_last_audio_or_foreign_ids_rejected'),
        cases.TrackTests('test_no_subtitles_allowed_video_preserved'),
    ])
