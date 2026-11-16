"""Keep downloaded tools private to MediAsist; never run system installers."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uygulama"))
from MedyaBilesenleri import component_root, candidate_directories


class PrivateMediaComponentLocationTests(unittest.TestCase):
    def test_component_root_is_mediassist_localappdata_not_program_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "AppData" / "Local"
            target = component_root({"LOCALAPPDATA": str(local), "ProgramFiles": str(Path(tmp) / "Windows Apps")})
            self.assertEqual(target, local / "MediAsist" / "components")
            self.assertFalse(target.exists(), "Discovery may not create folders or mutate installations")

    def test_owned_components_take_priority_over_system_installs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {"LOCALAPPDATA": str(root / "local"),
                   "ProgramFiles": str(root / "programs"),
                   "ProgramFiles(x86)": str(root / "programs-x86")}
            for group in ("ffmpeg", "mkvtoolnix", "7zip"):
                with self.subTest(group=group):
                    choices = candidate_directories(group, env=env, which=lambda executable: None)
                    self.assertEqual(choices[0], root / "local" / "MediAsist" / "components" / group)
                    self.assertTrue(all(path != Path(env["ProgramFiles"]) for path in choices))
            self.assertFalse((root / "local").exists())
            self.assertFalse((root / "programs").exists())


if __name__ == "__main__":
    unittest.main()
