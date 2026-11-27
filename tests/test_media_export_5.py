"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _media_export_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.RealMediaTests('test_real_mp3_merge_and_precise_clip_preserve_original'),
    ])
