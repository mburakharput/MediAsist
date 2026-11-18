"""Check that offline component pins and PackPilot handoff never drift."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uygulama"))
from MedyaBilesenPinleri import PINNED_FILES, MINIMUM_VERSION
from MedyaBilesenleri import GROUPS


class PackPilotHandoffTests(unittest.TestCase):
    def test_local_zip_member_hashes_match_reviewed_build_manifest(self):
        dependency = json.loads((ROOT / "build-dependency.json").read_text(encoding="utf-8"))
        files = dependency["files"]
        for group in GROUPS:
            expected = {
                relative.split("/", 1)[1].replace("/", "--"): digest
                for relative, digest in files.items()
                if relative.startswith(group + "/")
            }
            self.assertEqual(PINNED_FILES[group], expected)
            self.assertTrue(MINIMUM_VERSION[group])

    def test_packpilot_receives_flat_dist_without_inno(self):
        mapping = json.loads((ROOT / "windows-build.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping["application"], "MediAsist")
        self.assertEqual(mapping["executable"], "MediAsist.exe")
        self.assertEqual(mapping["default_mode"], "lightweight")
        self.assertFalse(mapping["setup_generated"])
        spec = (ROOT / "paketleme" / "MediAsist.spec").read_text(encoding="utf-8")
        self.assertIn("name='.'", spec)
        ps = (ROOT / "build-windows.ps1").read_text(encoding="utf-8")
        self.assertIn("[string]$Version", ps)
        self.assertNotIn("ISCC.exe", ps)
        self.assertNotIn("setup.iss", ps)

    def test_direct_official_downloads_need_no_own_release_zip(self):
        from MedyaBilesenResmi import OFFICIAL, official_archive_url
        self.assertEqual(set(OFFICIAL), set(GROUPS))
        for group, plan in OFFICIAL.items():
            with self.subTest(group=group):
                self.assertTrue(official_archive_url(plan["url"]))
                self.assertEqual(len(plan["sha256"]), 64)
                self.assertNotIn("uygulama-guncellemeleri", plan["url"])
                self.assertTrue(MINIMUM_VERSION[group])

    def test_missing_online_catalog_fails_closed(self):
        from MedyaBilesenKurulumu import PINNED_CATALOG, ComponentInstallError, install_component
        self.assertEqual(PINNED_CATALOG, {})
        with self.assertRaises(ComponentInstallError):
            install_component("ffmpeg", approved=True)


if __name__ == "__main__":
    unittest.main()
