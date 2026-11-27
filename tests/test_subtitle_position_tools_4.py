"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _subtitle_position_tools_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.PageNoticeTests('test_same_page_keeps_its_notice'),
        cases.PageNoticeTests('test_explicit_application_notice_survives_navigation'),
    ])
