"""Ensure long-running Qt suites retain full case coverage after splitting."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUPS = {
    "reference_composition": (10, 2, 5),
    "studio_workbench": (9, 3, 3),
    "sub_to_srt": (15, 3, 5),
}


class SplitGroupContractTests(unittest.TestCase):
    def test_all_cases_present_once_and_group_sizes_match(self):
        for name, (count, size, group_count) in GROUPS.items():
            with self.subTest(name=name):
                source = ast.parse((ROOT / "tests" / f"_{name}_cases.py").read_text(encoding="utf-8"))
                expected = {(group.name, method.name)
                            for group in source.body if isinstance(group, ast.ClassDef)
                            for method in group.body if isinstance(method, ast.FunctionDef)
                            and method.name.startswith("test_")}
                actual = []
                for number in range(1, group_count + 1):
                    wrapper = ast.parse((ROOT / "tests" / f"test_{name}_{number}.py").read_text(encoding="utf-8"))
                    items = [(call.func.attr, call.args[0].value)
                             for call in ast.walk(wrapper)
                             if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                             and isinstance(call.func.value, ast.Name) and call.func.value.id == "cases"]
                    self.assertEqual(len(items), size)
                    actual.extend(items)
                self.assertEqual(len(actual), count)
                self.assertEqual(set(actual), expected)

    def test_runner_maps_new_groups_and_no_old_patterns(self):
        import runpy
        runner = runpy.run_path(str(ROOT / "packaging" / "pr_tests.py"))
        names = {item for group in runner["MAPPING"].values() for item in group}
        for stem, (_, _, count) in GROUPS.items():
            self.assertNotIn(f"test_{stem}.py", names)
            for index in range(1, count + 1):
                self.assertIn(f"test_{stem}_{index}.py", names)
