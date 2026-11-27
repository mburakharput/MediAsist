"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _subtitle_destination_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.SubtitleDestinationTests('test_real_rar_subtitle_moves_beside_external_video'),
        cases.SubtitleDestinationTests('test_collision_and_duplicate_targets_are_blocked'),
    ])
