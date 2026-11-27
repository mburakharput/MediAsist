"""linked_video regression group 1/5; isolated module."""
import unittest
import _linked_video_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.MatchingTests("test_exact_name_and_language_tag_match_only_sibling_videos"),
        cases.MatchingTests("test_ambiguous_video_formats_are_not_guessed"),
        cases.MatchingTests("test_arbitrary_suffix_does_not_pair_unrelated_files"),
        cases.MatchingTests("test_probe_lists_bitmap_tracks_without_promising_text_conversion"),
        cases.MatchingTests("test_bitmap_extraction_is_rejected_without_touching_video"),
    ])
