"""linked_video regression group 5/5; isolated module."""
import unittest
import _linked_video_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.RealEmbeddedTests("test_real_embedded_subtitle_opens_private_copy_without_video_change"),
    ])
