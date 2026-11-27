"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _media_export_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.ExportSafetyTests('test_wrong_output_stream_type_is_rejected'),
        cases.ExportSafetyTests('test_bitmap_subtitles_cannot_be_silently_converted_to_text'),
        cases.ExportSafetyTests('test_merge_only_selected_streams_and_rejects_duplicates'),
    ])
