"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _mkv_tracks_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.TrackUITests('test_inline_confirmation_and_clear_preserve_sources'),
        cases.TrackUITests('test_track_toggles_and_automatic_reset'),
    ])
