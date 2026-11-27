"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _mkv_tracks_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.TrackTests('test_verify_selected_audio_checks_language'),
        cases.TrackTests('test_no_permanent_backup_after_verified_success'),
        cases.TrackTests('test_failed_final_verification_restores_original_without_deleting_backup_early'),
    ])
