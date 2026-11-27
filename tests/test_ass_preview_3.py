"""Isolated MediAsist regression group; all source tests retained."""
import unittest
import _ass_preview_cases as cases

def load_tests(loader, standard_tests, pattern):
    return unittest.TestSuite([
        cases.LiveStudioIntegrationTests('test_advanced_controls_update_loaded_video_even_while_paused'),
        cases.LiveStudioIntegrationTests('test_ass_export_uses_editor_draft_without_writing_source_srt'),
        cases.LibassRenderTests('test_exported_ass_really_renders_above_and_below_in_libass'),
    ])
