"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _pairing_controls_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.PairingTests('test_ten_videos_nine_subtitles_identifies_exact_missing_file'),
        cases.PairingTests('test_same_counts_do_not_hide_mismatched_names'),
    ])
