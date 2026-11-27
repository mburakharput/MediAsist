"""Isolated sub_to_srt regression group 1/5: 3 existing cases."""
import unittest
import _sub_to_srt_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.TextSubTests('test_microdvd_header_converts_frames_and_turkish_text'),
        cases.TextSubTests('test_frame_rate_must_be_explicit_when_header_is_missing'),
        cases.TextSubTests('test_fractional_frame_rate_uses_video_time_correctly'),
    ])
