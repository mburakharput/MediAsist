"""Lightweight build routing contract; no real tools, downloads or installs."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
import hashlib
import os
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uygulama"))
import BilesenYollari as paths
from MedyaBilesenleri import component_root, candidate_directories
import BilesenYollari as resolver
import MedyaBilesenKurulumu as installer
import MedyaBilesenPinleri as pins


class LightweightBuildTests(unittest.TestCase):
    def test_standard_frozen_build_preserves_bundled_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(sys, "frozen", True, create=True), \
                 patch.object(paths, "KAYNAK_KLASORU", Path(tmp)), \
                 patch.object(paths, "BUNDLED_ROOT", Path(tmp)), \
                 patch.object(paths, "_external_tool",
                              side_effect=AssertionError("external access prohibited")):
                self.assertFalse(paths.lightweight_build())
                self.assertTrue(paths.bundled_only())
                self.assertIsNone(paths.find_tool("ffmpeg"))

    def test_lightweight_marker_activates_external_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lightweight-media.json").write_text(
                json.dumps({"schema": 1, "mode": "lightweight"}))
            with patch.object(sys, "frozen", True, create=True), \
                 patch.object(paths, "KAYNAK_KLASORU", root), \
                 patch.object(paths, "BUNDLED_ROOT", root), \
                 patch.object(paths, "_external_tool", return_value="C:/tools/ffmpeg.exe") as external:
                self.assertTrue(paths.lightweight_build())
                self.assertFalse(paths.bundled_only())
                self.assertEqual(paths.find_tool("ffmpeg"), "C:/tools/ffmpeg.exe")
                external.assert_called_once_with("ffmpeg")

    def test_frozen_lightweight_mode_respects_bundled_only_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lightweight-media.json").write_text('{"schema":1,"mode":"lightweight"}')
            with patch.object(sys, "frozen", True, create=True), \
                 patch.object(paths, "KAYNAK_KLASORU", root), \
                 patch.object(paths, "BUNDLED_ROOT", root), \
                 patch.dict("os.environ", {"MEDIASIST_BUNDLED_ONLY": "1"}), \
                 patch.object(paths, "_external_tool",
                              side_effect=AssertionError("external lookup prohibited")):
                self.assertTrue(paths.bundled_only())
                self.assertIsNone(paths.find_tool("ffmpeg"))

    def test_bad_marker_never_enables_external_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lightweight-media.json").write_text('{"mode":"lightweight"}')
            with patch.object(sys, "frozen", True, create=True), \
                 patch.object(paths, "KAYNAK_KLASORU", root):
                self.assertFalse(paths.lightweight_build())

    def test_external_group_requires_compatibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "ffmpeg.exe").write_bytes(b"fake")
            (folder / "ffprobe.exe").write_bytes(b"fake")
            with patch("MedyaBilesenleri.candidate_directories", return_value=[folder]), \
                 patch("MedyaBilesenleri.component_root",
                       return_value=folder.parent / "owned"), \
                 patch("MedyaBilesenUyumlulugu.check_compatibility",
                       return_value={"status": "version_mismatch"}):
                self.assertIsNone(paths._external_tool("ffmpeg"))
            with patch("MedyaBilesenleri.candidate_directories", return_value=[folder]), \
                 patch("MedyaBilesenleri.component_root",
                       return_value=folder.parent / "owned"), \
                 patch("MedyaBilesenUyumlulugu.check_compatibility",
                       return_value={"status": "compatible", "version": "9.0.2"}):
                self.assertEqual(paths._external_tool("ffprobe"), str(folder / "ffprobe.exe"))

    def test_owned_component_hash_must_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "ffmpeg.exe").write_bytes(b"ffmpeg")
            (folder / "ffprobe.exe").write_bytes(b"ffprobe")
            import hashlib
            files = {name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
                     for name in ("ffmpeg.exe", "ffprobe.exe")}
            (folder / ".mediasist-managed.json").write_text(json.dumps({
                "schema": 1, "managed_by": "MediAsist", "component": "ffmpeg", "files": files
            }))
            self.assertTrue(paths._managed_files_valid("ffmpeg", folder))
            (folder / "ffprobe.exe").write_bytes(b"tampered")
            self.assertFalse(paths._managed_files_valid("ffmpeg", folder))

    def test_unknown_tool_is_not_executed(self):
        self.assertIsNone(paths.find_tool("../ffmpeg"))
        self.assertIsNone(paths.find_tool("arbitrary"))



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




class LightweightComponentIntegrationTests(unittest.TestCase):
    def test_local_reviewed_component_is_resolved_in_frozen_lightweight_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundled = root / "bundle"
            bundled.mkdir()
            (bundled / "lightweight-media.json").write_text('{"schema":1,"mode":"lightweight"}')
            owned_root = root / "components"
            source = root / "reviewed.zip"
            files = {"ffmpeg.exe": b"synthetic-ffmpeg", "ffprobe.exe": b"synthetic-ffprobe"}
            hashes = {name: hashlib.sha256(data).hexdigest()
                      for name, data in files.items()}
            with zipfile.ZipFile(source, "w") as zip_handle:
                for name, data in files.items():
                    zip_handle.writestr(name, data)
            with patch.dict(pins.PINNED_FILES, {"ffmpeg": hashes}), \
                 patch.object(installer, "check_compatibility",
                              return_value={"status": "compatible", "version": "9.0.2"}):
                installer.install_local_reviewed("ffmpeg", source, approved=True, root=owned_root)
            managed = owned_root / "ffmpeg"
            self.assertTrue((managed / ".mediasist-managed.json").is_file())
            with patch.object(sys, "frozen", True, create=True), \
                 patch.object(resolver, "KAYNAK_KLASORU", bundled), \
                 patch.object(resolver, "BUNDLED_ROOT", bundled / "araclar"), \
                 patch.dict(os.environ, {"MEDIASIST_BUNDLED_ONLY": "0"}), \
                 patch("MedyaBilesenleri.component_root", return_value=owned_root), \
                 patch("MedyaBilesenleri.candidate_directories", return_value=[managed]), \
                 patch("MedyaBilesenUyumlulugu.check_compatibility",
                       return_value={"status": "compatible", "version": "9.0.2"}):
                self.assertTrue(resolver.lightweight_build())
                self.assertEqual(resolver.find_tool("ffmpeg"), str(managed / "ffmpeg.exe"))
                self.assertEqual(resolver.find_tool("ffprobe"), str(managed / "ffprobe.exe"))
                self.assertEqual(resolver.origin("ffmpeg"), "Harici bileşen")
                (managed / "ffmpeg.exe").write_bytes(b"tampered")
                self.assertIsNone(resolver.find_tool("ffmpeg"))



if __name__ == "__main__":
    unittest.main()
