"""Test component center diagnostics without GUI, installers or real executables."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uygulama"))
import MedyaBilesenGorunum as ui

class ComponentCenterDiagnosticsTests(unittest.TestCase):
    def test_all_ready_displayed_but_not_marked_as_in_use(self):
        paths = {"ffmpeg": ["C:/tools/ffmpeg"], "mkvtoolnix": ["C:/tools/mkv"],
                 "7zip": ["C:/tools/7z"]}
        seen = []
        def checker(group, folder):
            seen.append((group, folder))
            return {"status": "compatible", "version": "9.0.2"}
        records = ui.scan_external_components(
            candidate_provider=lambda group: paths[group], compatibility_checker=checker)
        self.assertEqual(len(seen), 3)
        self.assertEqual(len(records), 3)
        self.assertTrue(all(record["ready"] for record in records))
        self.assertTrue(all(record["state"] == "Uyumlu aday" for record in records))
        rows = ui.diagnostic_table_rows(records)
        self.assertEqual(len(rows), 3)
        self.assertIn("paketli", rows[0][3])

    def test_first_bad_candidate_does_not_hide_next_valid(self):
        checked = []
        def checker(group, folder):
            checked.append(folder)
            return {"status": "compatible", "version": "26.05"} if folder == "valid" else {"status": "missing"}
        records = ui.scan_external_components(
            candidate_provider=lambda g: ["missing", "valid"],
            compatibility_checker=checker)
        self.assertTrue(all(r["ready"] for r in records))
        self.assertEqual(len(checked), 6)

    def test_empty_candidate_list_is_not_ready(self):
        records = ui.scan_external_components(candidate_provider=lambda g: [],
                                               compatibility_checker=lambda *a: self.fail("must not execute"))
        self.assertTrue(all(r["state"] == "Bulunamadı" for r in records))
        self.assertTrue(all(not r["ready"] for r in records))

    def test_incompatible_candidates_are_not_marked_usable(self):
        records = ui.scan_external_components(
            candidate_provider=lambda g: ["bad"],
            compatibility_checker=lambda *a: {"status": "version_mismatch"})
        self.assertTrue(all(r["state"] == "Kontrol gerekli" for r in records))
        self.assertIn("sürümleri uyuşmuyor", records[0]["detail"])

    def test_rows_show_location_only_in_tooltip_column(self):
        data = [{"group": "7zip", "label": "7-Zip", "state": "Uyumlu aday",
                 "version": "26.05", "path": "C:/Program Files/7-Zip",
                 "detail": "Bulundu", "ready": True}]
        row = ui.diagnostic_table_rows(data)[0]
        self.assertEqual(row[4], "C:/Program Files/7-Zip")
        self.assertEqual(row[2], "Sürüm: 26.05")
