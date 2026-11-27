"""Isolated studio_workbench regression group 1/3: 3 existing cases."""
import unittest
import _studio_workbench_cases as cases


def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.WorkbenchTests('test_layout_callback_ignores_deleted_qt_child_wrapper'),
        cases.WorkbenchTests('test_one_file_is_single_and_two_distinct_files_open_two_columns'),
        cases.WorkbenchTests('test_video_and_table_share_workbench_and_keep_player'),
    ])
