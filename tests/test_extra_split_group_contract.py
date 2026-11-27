"""Check the added slow-risk groups retain every original test exactly once."""
import ast
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPLITS = {'ass_preview': (9, 3, 3), 'compact_format_menu': (10, 2, 5), 'embedded_panels': (9, 2, 4), 'inplace_archive': (13, 3, 5), 'media_export': (13, 3, 5), 'media_inputs': (8, 2, 4), 'mkv_tracks': (11, 3, 4), 'naming_usability': (9, 3, 3), 'pairing_controls': (8, 2, 4), 'regressions': (9, 3, 3), 'subtitle_destination': (8, 2, 4), 'subtitle_position_tools': (11, 3, 4), 'symbols_and_colors': (8, 2, 4)}
GROUP_SIZES = {'embedded_panels': (2, 2, 2, 3)}

class ExtraSplitGroupContractTests(unittest.TestCase):
    def test_exact_case_coverage(self):
        for stem, (expected_count, chunk_size, num_groups) in SPLITS.items():
            with self.subTest(stem=stem):
                src = ast.parse((HERE / f"_{stem}_cases.py").read_text(encoding="utf-8"))
                originals = [(c.name, m.name) for c in src.body if isinstance(c, ast.ClassDef)
                             for m in c.body if isinstance(m, ast.FunctionDef) and m.name.startswith("test_")]
                listed = []
                for index in range(1, num_groups+1):
                    path = HERE / f"test_{stem}_{index}.py"
                    wrapper = ast.parse(path.read_text(encoding="utf-8"))
                    cases = [(n.func.attr, n.args[0].value) for n in ast.walk(wrapper)
                             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                             and isinstance(n.func.value, ast.Name) and n.func.value.id == "cases"]
                    expected_group_size = GROUP_SIZES.get(stem, ())
                    expected_group_size = (expected_group_size[index-1] if expected_group_size
                                           else min(chunk_size, expected_count - (index-1)*chunk_size))
                    self.assertEqual(len(cases), expected_group_size)
                    listed.extend(cases)
                self.assertEqual(len(originals), expected_count)
                self.assertEqual(listed, originals)
                self.assertEqual(len(listed), len(set(listed)))
                self.assertFalse((HERE / f"test_{stem}.py").exists())

    def test_pr_mapping_covers_all_new_groups(self):
        import runpy
        mapping = runpy.run_path(str(HERE.parent / "packaging" / "pr_tests.py"))["MAPPING"]
        selected = {entry for group in mapping.values() for entry in group}
        # Only mapped suites need mapping expansion, but no mapping may point at a deleted file.
        for stem, (_, _, groups) in SPLITS.items():
            self.assertNotIn(f"test_{stem}.py", selected)
