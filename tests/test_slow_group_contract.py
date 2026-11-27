"""Pure structural coverage checks for slow-test sharding."""
import ast
import runpy
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

class SlowGroupContractTests(unittest.TestCase):
    def test_each_case_appears_once(self):
        manifests = runpy.run_path(str(ROOT / 'Test-Tam-Regresyon.py'))['SLOW_SPLITS']
        for original, names in manifests.items():
            with self.subTest(original=original):
                original_tree = ast.parse((HERE / original).read_text(encoding='utf-8'))
                if original in ('test_inline_utilities.py', 'test_translation_connection.py'):
                    expected = [(cls.name, node.name) for cls in original_tree.body if isinstance(cls, ast.ClassDef)
                                for node in cls.body if isinstance(node, ast.FunctionDef) and node.name.startswith('test_')]
                else:
                    expected = [(node.func.attr, node.args[0].value) for node in ast.walk(original_tree)
                                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                                and isinstance(node.func.value, ast.Name) and node.func.value.id == 'cases']
                actual = []
                for name in names:
                    tree = ast.parse((HERE / name).read_text(encoding='utf-8'))
                    actual.extend((node.func.attr, node.args[0].value) for node in ast.walk(tree)
                                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                                  and isinstance(node.func.value, ast.Name) and node.func.value.id == 'cases')
                self.assertEqual(actual, expected)
                self.assertEqual(len(actual), len(set(actual)))
                self.assertEqual(len(names), (len(expected)+ (2 if len(expected)%2 else 1)-1)//(3 if len(expected)%2 else 2))

    def test_regression_runner_skips_originals(self):
        runner = runpy.run_path(str(ROOT / 'Test-Tam-Regresyon.py'))
        filenames = [path.name for path in runner['test_files']()]
        for original, parts in runner['SLOW_SPLITS'].items():
            self.assertNotIn(original, filenames)
            for part in parts:
                self.assertEqual(filenames.count(part), 1)

    def test_pr_test_runner_expands_focused_files(self):
        runner = runpy.run_path(str(ROOT / 'packaging' / 'pr_tests.py'))
        self.assertEqual(runner['SLOW_SPLITS'], runpy.run_path(str(ROOT / 'Test-Tam-Regresyon.py'))['SLOW_SPLITS'])
