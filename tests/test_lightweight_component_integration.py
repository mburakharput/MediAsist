"""End-to-end source-mode simulation: approved ZIP becomes a validated runtime tool."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uygulama"))
import BilesenYollari as resolver
import MedyaBilesenKurulumu as installer
import MedyaBilesenPinleri as pins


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
