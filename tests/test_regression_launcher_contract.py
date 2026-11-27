"""Keep the supported Windows regression launcher predictable."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "Test-Tam-Regresyon.ps1"


class RegressionLauncherContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = LAUNCHER.read_text(encoding="utf-8-sig")

    def test_python_313_is_preferred_to_314(self):
        self.assertIn("@('3.13','3.14')", self.source)
        self.assertIn("--version", self.source)

    def test_launcher_does_not_use_inline_python_probe(self):
        self.assertNotIn("-c 'import sys", self.source)
        self.assertIn("Python 3.13 or 3.14 was not found", self.source)

    def test_build_dependencies_and_single_general_runner_are_used(self):
        self.assertIn("requirements-build.txt", self.source)
        self.assertIn("Test-Tam-Regresyon.py", self.source)


if __name__ == "__main__":
    unittest.main()
