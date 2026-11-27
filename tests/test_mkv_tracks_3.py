"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _mkv_tracks_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.EmbeddingTests('test_matching_language_and_ambiguity'),
        cases.EmbeddingTests('test_embedding_source_change_blocked'),
        cases.EmbeddingTests('test_existing_embedded_track_not_duplicated'),
    ])
