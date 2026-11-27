"""PR regression execution must isolate Qt test modules even on the full fallback."""
import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
runner = runpy.run_path(str(ROOT / 'packaging' / 'pr_tests.py'))

class PRTestRunnerTests(unittest.TestCase):
    def run_with_files(self, changed, codes, full=False):
        with tempfile.TemporaryDirectory(dir=ROOT / 'tests') as folder:
            root = Path(folder)
            (root / 'tests').mkdir()
            for name in ('test_alpha.py', 'test_beta.py'):
                (root / 'tests' / name).write_text('', encoding='utf-8')
            old = Path.cwd()
            try:
                os.chdir(root)
                with patch('subprocess.check_output', return_value=changed), patch('subprocess.call', side_effect=codes) as calls:
                    result = runner['main'](full=full)
                    return result, calls.call_args_list
            finally:
                os.chdir(old)

    def test_timeout_returns_failure_without_running_following_files(self):
        with patch('subprocess.check_output', return_value='docs/checkpoint.md\n'), \
             patch('subprocess.call', side_effect=__import__('subprocess').TimeoutExpired('unittest', 180)) as run:
            with __import__('tempfile').TemporaryDirectory(dir=ROOT / 'tests') as folder:
                root = Path(folder)
                (root / 'tests').mkdir()
                (root / 'tests' / 'test_alpha.py').write_text('', encoding='utf-8')
                old = Path.cwd()
                try:
                    os.chdir(root)
                    result = runner['main']()
                finally:
                    os.chdir(old)
        self.assertEqual(result, 124)
        self.assertEqual(run.call_count, 1)

    def test_document_change_runs_every_file_in_separate_process(self):
        result, calls = self.run_with_files('docs/checkpoint.md\n', [0, 0])
        self.assertEqual(result, 0)
        self.assertEqual([c.args[0][-2] for c in calls], ['test_alpha.py', 'test_beta.py'])
        self.assertTrue(all('-p' in c.args[0] for c in calls))

    def test_unknown_source_keeps_full_coverage(self):
        result, calls = self.run_with_files('uygulama/new_shared_module.py\n', [0, 0])
        self.assertEqual(result, 0)
        self.assertEqual(len(calls), 2)

    def test_failure_is_propagated(self):
        result, calls = self.run_with_files('docs/checkpoint.md\n', [7])
        self.assertEqual(result, 7)
        self.assertEqual(len(calls), 1)

    def test_focused_selection_still_runs_the_requested_file(self):
        result, calls = self.run_with_files('tests/test_beta.py\n', [0])
        self.assertEqual(result, 0)
        self.assertEqual(calls[0].args[0][-2], 'test_beta.py')

    def test_focused_test_map_never_refers_to_deleted_files(self):
        from pathlib import Path
        names = {file.name for file in (ROOT / "tests").glob("test_*.py")}
        mapping = runner["MAPPING"]
        missing = sorted({name for files in mapping.values() for name in files if name not in names})
        self.assertEqual(missing, [])
        self.assertTrue(all(len(files) == len(set(files)) for files in mapping.values()))

    def test_dedicated_ci_component_tests_are_not_repeated_in_pr_runner(self):
        component = "test_official_media_install.py"
        with patch('subprocess.check_output',
                   return_value="uygulama/MedyaBilesenResmi.py\n"), \
             patch('subprocess.call', return_value=0) as run:
            result = runner["main"](exclude_component_ci=True)
        self.assertEqual(result, 0)
        executed = [call.args[0][-2] for call in run.call_args_list]
        self.assertNotIn(component, executed)
        self.assertTrue(all(
            name not in runner["CI_COMPONENT_TESTS"] for name in executed
        ))

    def test_dedicated_media_suite_runs_only_when_manually_dispatched(self):
        workflow = (ROOT / ".github/workflows/windows.yml").read_text(encoding="utf-8")
        start = workflow.index("      - name: Lightweight media component security and UI-model tests")
        end = workflow.index("      - name:", start + 10)
        block = workflow[start:end]
        import re
        names = set(re.findall(r"'(test_[a-z0-9_]+\.py)'", block))
        self.assertEqual(names, runner["CI_COMPONENT_TESTS"])
        self.assertIn("workflow_dispatch:", workflow)
        self.assertNotIn("pull_request:", workflow)
        self.assertIn("python packaging/pr_tests.py --all", workflow)

    def test_excluding_ci_component_group_does_not_change_full_mode(self):
        self.assertFalse(set(runner["CI_COMPONENT_TESTS"]) -
                         {path.name for path in (ROOT / "tests").glob("test_*.py")})
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as folder:
            root = Path(folder)
            (root / "tests").mkdir()
            (root / "tests" / "test_official_media_install.py").write_text("", encoding="utf-8")
            old = Path.cwd()
            try:
                os.chdir(root)
                with patch('subprocess.call', return_value=0) as run:
                    result = runner["main"](full=True, exclude_component_ci=True)
                self.assertEqual(result, 0)
                self.assertEqual(run.call_args_list[0].args[0][-2], "test_official_media_install.py")
            finally:
                os.chdir(old)

    def test_full_mode_runs_all_files_even_when_change_is_focused(self):
        result, calls = self.run_with_files('tests/test_beta.py\n', [0, 0], full=True)
        self.assertEqual(result, 0)
        self.assertEqual([c.args[0][-2] for c in calls], ['test_alpha.py', 'test_beta.py'])

if __name__ == '__main__':
    unittest.main()
