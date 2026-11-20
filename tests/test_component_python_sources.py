"""Check generated component modules are valid Python before any UI import."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ComponentSourceSyntaxTests(unittest.TestCase):
    def test_pinned_catalogues_parse_as_python(self):
        for name in ("MedyaBilesenDagitim.py", "MedyaBilesenPinleri.py"):
            with self.subTest(module=name):
                source = (ROOT / "uygulama" / name).read_text(encoding="utf-8")
                ast.parse(source, filename=name)
                self.assertFalse(source.startswith('"""') and r"\n" in source.split('"""', 2)[1],
                                 "Module docstring has literal backslash-n escapes")

    def test_component_installer_and_catalog_generator_parse(self):
        for relative in ("uygulama/MedyaBilesenResmi.py",
                         "uygulama/MedyaBilesenKurulumu.py",
                         "packaging/create_component_catalog.py",
                         "uygulama/ModernModuller.py"):
            with self.subTest(module=relative):
                ast.parse((ROOT / relative).read_text(encoding="utf-8"), filename=relative)


if __name__ == "__main__":
    unittest.main()
