"""Isolated sub_to_srt regression group 2/5: 3 existing cases."""
import unittest
import _sub_to_srt_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.TextSubTests('test_subviewer_and_mpl2_time_based_formats'),
        cases.TextSubTests('test_binary_vobsub_is_rejected_without_fake_srt'),
        cases.TextSubTests('test_bad_ranges_and_unrecognized_rows_fail_without_skipping_data'),
    ])
