"""Verify reviewed release catalogue creation and URL rejection without networking."""
import importlib.util
import json
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import hashlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uygulama"))
import MedyaBilesenKurulumu as install
sys.path.insert(0, str(ROOT / "packaging"))
import create_component_catalog as catalog


def sha(data):
    return hashlib.sha256(data).hexdigest()


class ReleaseCatalogueTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bundles = self.root / "bundles"
        self.bundles.mkdir()
        self.files = {
            "ffmpeg": {"ffmpeg.exe": sha(b"ffmpeg"), "ffprobe.exe": sha(b"ffprobe")},
            "mkvtoolnix": {"mkvmerge.exe": sha(b"mkvmerge"),
                          "mkvextract.exe": sha(b"mkvextract"),
                          "mkvpropedit.exe": sha(b"mkvpropedit")},
            "7zip": {"7z.exe": sha(b"7z"), "7z.dll": sha(b"7zdll")},
        }
        self.patcher = patch.dict(catalog.PINNED_FILES, self.files, clear=True)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.write_zips()

    def write_zips(self):
        for group, names in self.files.items():
            with zipfile.ZipFile(self.bundles / f"MediAsist-{group}-reviewed.zip", "w") as z:
                for name in names:
                    payload = name[:-4].encode() if name.endswith(".exe") else name.encode()
                    if group == "ffmpeg":
                        payload = name[:-4].encode()
                    z.writestr(name, payload)

    def test_catalogue_generation_requires_exact_member_hashes(self):
        self.write_zips()
        self.files = {
            "ffmpeg": {"ffmpeg.exe": sha(b"ffmpeg"), "ffprobe.exe": sha(b"ffprobe")},
            "mkvtoolnix": {"mkvmerge.exe": sha(b"mkvmerge"),
                          "mkvextract.exe": sha(b"mkvextract"),
                          "mkvpropedit.exe": sha(b"mkvpropedit")},
            "7zip": {"7z.exe": sha(b"7z"), "7z.dll": sha(b"7z.dll")},
        }
        catalog.PINNED_FILES.clear()
        catalog.PINNED_FILES.update(self.files)
        # Correct the synthetic fixture for the 7-Zip DLL.
        with zipfile.ZipFile(self.bundles / "MediAsist-7zip-reviewed.zip", "w") as z:
            z.writestr("7z.exe", b"7z")
            z.writestr("7z.dll", b"7z.dll")
        target = self.root / "MedyaBilesenDagitim.py"
        result = catalog.produce(self.bundles, "MediAsist-v1.0.0", target)
        self.assertEqual(set(result), set(self.files))
        self.assertTrue(all(install._approved_url(item["url"]) for item in result.values()))
        self.assertTrue(target.is_file())

    def test_modified_member_rejected(self):
        with zipfile.ZipFile(self.bundles / "MediAsist-ffmpeg-reviewed.zip", "w") as z:
            z.writestr("ffmpeg.exe", b"changed")
            z.writestr("ffprobe.exe", b"ffprobe")
        with self.assertRaises(catalog.CatalogueError):
            catalog.produce(self.bundles, "MediAsist-v1.0.0", self.root / "out.py")

    def test_unpublished_or_other_repo_urls_rejected(self):
        urls = [
            "https://example.invalid/file.zip",
            "http://github.com/mburakharput/uygulama-guncellemeleri/releases/download/v1/a.zip",
            "https://github.com/other/repo/releases/download/v1/a.zip",
            "https://github.com/mburakharput/uygulama-guncellemeleri/releases/download/v1/../../a.zip",
            "https://github.com/mburakharput/uygulama-guncellemeleri/releases/download/v1/a.exe",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertFalse(install._approved_url(url))
        self.assertTrue(install._approved_url(
            "https://github.com/mburakharput/uygulama-guncellemeleri/releases/download/MediAsist-v1.0.0/MediAsist-ffmpeg-reviewed.zip"
        ))

    def test_bad_tag_rejected_before_output(self):
        with self.assertRaises(catalog.CatalogueError):
            catalog.produce(self.bundles, "../bad", self.root / "out.py")
        self.assertFalse((self.root / "out.py").exists())


if __name__ == "__main__":
    unittest.main()
