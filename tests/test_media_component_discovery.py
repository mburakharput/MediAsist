"""No installations, downloads, user media or real executables are touched."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uygulama"))
import MedyaBilesenleri as discovery
import MedyaBilesenGorunum as ui
import BilesenYollari as tool_paths
import MedyaBilesenUyumlulugu as compatibility
from BilesenDurumKontrolu import installation_checks


class ComponentDiscoveryTests(unittest.TestCase):
    def make_tools(self, root, group):
        folder = Path(root) / group
        folder.mkdir()
        for name in discovery.GROUPS[group]["files"]:
            (folder / name).write_bytes(b"synthetic")
        return folder

    def test_complete_ffmpeg_pair_is_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.make_tools(tmp, "ffmpeg")
            runner = Mock(return_value=subprocess.CompletedProcess(
                [], 0, "ffmpeg version 9.0.2 full build", ""
            ))
            result = discovery.inspect_component("ffmpeg", directories=[folder], runner=runner)
            self.assertEqual((result["status"], result["version"]), ("ready", "9.0.2"))
            self.assertIn("ffprobe.exe", result["tools"])
            self.assertEqual(runner.call_args.kwargs["timeout"], 10)
            self.assertEqual(runner.call_args.kwargs["stdin"], subprocess.DEVNULL)
            self.assertEqual(runner.call_args.kwargs["creationflags"],
                             getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def test_incomplete_ffmpeg_pair_never_executes(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "ffmpeg.exe").write_bytes(b"synthetic")
            runner = Mock(side_effect=AssertionError("must not execute"))
            result = discovery.inspect_component("ffmpeg", directories=[folder], runner=runner)
            self.assertEqual(result["status"], "missing_or_incompatible")
            runner.assert_not_called()

    def test_incomplete_mkvtoolnix_does_not_count_as_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "mkvmerge.exe").write_bytes(b"synthetic")
            result = discovery.inspect_component("mkvtoolnix", directories=[folder])
            self.assertIn("mkvextract.exe", result["candidates"][0]["missing"])

    def test_sevenzip_dll_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "7z.exe").write_bytes(b"synthetic")
            result = discovery.inspect_component("7zip", directories=[folder])
            self.assertIn("7z.dll", result["candidates"][0]["missing"])

    def test_versions_mkv_and_7zip(self):
        cases = (("mkvtoolnix", "mkvmerge v103.0 ('Title')", "103.0"),
                 ("7zip", "7-Zip 26.05 (x64)", "26.05"))
        for group, stdout, expected in cases:
            with self.subTest(group=group), tempfile.TemporaryDirectory() as tmp:
                folder = self.make_tools(tmp, group)
                runner = Mock(return_value=subprocess.CompletedProcess([], 0, stdout, ""))
                result = discovery.inspect_component(group, directories=[folder], runner=runner)
                self.assertEqual(result["version"], expected)

    def test_invalid_version_output_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.make_tools(tmp, "ffmpeg")
            runner = Mock(return_value=subprocess.CompletedProcess([], 0, "hello", ""))
            self.assertEqual(discovery.inspect_component(
                "ffmpeg", directories=[folder], runner=runner
            )["status"], "missing_or_incompatible")

    def test_probe_failure_does_not_break_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.make_tools(tmp, "ffmpeg")
            runner = Mock(side_effect=subprocess.TimeoutExpired("ffmpeg", 10))
            result = discovery.inspect_component("ffmpeg", directories=[folder], runner=runner)
            self.assertEqual(result["status"], "missing_or_incompatible")

    def test_fallback_to_next_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing"
            ready = self.make_tools(tmp, "ffmpeg")
            runner = Mock(return_value=subprocess.CompletedProcess(
                [], 0, "ffmpeg version 9.0.2", ""
            ))
            result = discovery.inspect_component(
                "ffmpeg", directories=[missing, ready], runner=runner
            )
            self.assertEqual(result["directory"], str(ready))

    def test_unknown_component_rejected(self):
        with self.assertRaises(ValueError):
            discovery.inspect_component("../other", directories=[])
        with self.assertRaises(ValueError):
            discovery.candidate_directories("../other")

    def test_owned_directory_is_under_localappdata(self):
        env = {"LOCALAPPDATA": r"C:\Users\Example\AppData\Local"}
        path = discovery.component_root(env)
        self.assertEqual(path.parts[-2:], ("MediAsist", "components"))

    def test_tool_group_resolution_probes_once_for_all_executables(self):
        folder = Path("synthetic-ffmpeg-folder")
        checker = Mock(return_value={"status": "compatible", "version": "9.0.2"})
        with patch.object(discovery, "candidate_directories", return_value=[folder]), \
                patch.object(compatibility, "check_compatibility", checker), \
                patch.object(Path, "is_file", return_value=True):
            found = tool_paths.find_group_tools("ffmpeg")
        self.assertEqual(checker.call_count, 1)
        self.assertEqual(set(found), {"ffmpeg", "ffprobe"})

    def test_lightweight_status_reuses_group_result_for_all_rows(self):
        def group_tools(group):
            return {name: name + '.exe' for name, belongs in tool_paths.GROUP.items()
                    if belongs == group}
        with patch.object(tool_paths, 'lightweight_build', return_value=True), \
                patch.object(tool_paths, 'bundled_only', return_value=False), \
                patch.object(tool_paths, 'bundled_path', return_value=None), \
                patch.object(tool_paths, 'find_group_tools', side_effect=group_tools) as groups, \
                patch.object(tool_paths, 'find_tool') as individual:
            rows = {row[0]: row for row in installation_checks()}
        self.assertEqual([call.args[0] for call in groups.call_args_list], list(discovery.GROUPS))
        individual.assert_not_called()
        for name in tool_paths.GROUP:
            self.assertEqual(rows[name][4], name + '.exe')
        self.assertEqual(rows['RAR açıcı'][4], '7z.exe')

    def test_scan_three_groups_without_real_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            directories = {}
            for group in discovery.GROUPS:
                directories[group] = [Path(tmp) / group]
            results = discovery.scan_components(directory_map=directories)
            self.assertEqual(set(results), set(discovery.GROUPS))
            self.assertTrue(all(item["status"] == "missing_or_incompatible" for item in results.values()))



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

if __name__ == "__main__":
    unittest.main()
