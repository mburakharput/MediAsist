"""Regression tests for flat dist zip artifact and private data exclusions."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "paketleme" / "PaketiArsivle.py"
spec = importlib.util.spec_from_file_location("mediasist_zip_build", SOURCE)
archive = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archive)


class FlatDistributionArchiveTests(unittest.TestCase):
    def setup_tree(self, tmp):
        root = Path(tmp)
        (root / "dist" / "_internal").mkdir(parents=True)
        (root / "paketleme").mkdir()
        (root / "paketleme" / "surum.json").write_text(json.dumps({"version": "1.2.3"}))
        (root / "dist" / "MediAsist.exe").write_bytes(b"synthetic exe")
        (root / "dist" / "_internal" / "runtime.dll").write_bytes(b"dll")
        return root

    def test_archive_has_flat_root_and_not_nested_app_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.setup_tree(tmp)
            with patch.object(archive, "ROOT", root), patch.object(archive, "BUNDLE", root / "dist"):
                archive.main()
            package = root / "release" / "MediAsist-1.2.3-Bagimsiz-Windows-x64.zip"
            self.assertTrue(package.is_file())
            with zipfile.ZipFile(package) as bundle:
                self.assertEqual(set(bundle.namelist()), {"MediAsist.exe", "_internal/runtime.dll"})
            self.assertTrue(package.with_suffix(".zip.sha256").is_file())
            self.assertFalse(list((root / "dist").glob("*.zip")))

    def test_private_data_blocks_archiving(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.setup_tree(tmp)
            (root / "dist" / "_internal" / "user.db").write_bytes(b"synthetic")
            with patch.object(archive, "ROOT", root), patch.object(archive, "BUNDLE", root / "dist"):
                with self.assertRaisesRegex(RuntimeError, "Kişisel veri"):
                    archive.main()
            self.assertFalse((root / "release" / "MediAsist-1.2.3-Bagimsiz-Windows-x64.zip").exists())

    def test_missing_exe_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.setup_tree(tmp)
            (root / "dist" / "MediAsist.exe").unlink()
            with patch.object(archive, "ROOT", root), patch.object(archive, "BUNDLE", root / "dist"):
                with self.assertRaises(RuntimeError):
                    archive.main()


if __name__ == "__main__":
    unittest.main()
