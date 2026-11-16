"""No installations, downloads, user media or real executables are touched."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uygulama"))
import MedyaBilesenleri as discovery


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

    def test_scan_three_groups_without_real_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            directories = {}
            for group in discovery.GROUPS:
                directories[group] = [Path(tmp) / group]
            results = discovery.scan_components(directory_map=directories)
            self.assertEqual(set(results), set(discovery.GROUPS))
            self.assertTrue(all(item["status"] == "missing_or_incompatible" for item in results.values()))


if __name__ == "__main__":
    unittest.main()
