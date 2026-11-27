"""Synthetic component compatibility tests; never execute real user tools."""
from pathlib import Path
from unittest.mock import Mock
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uygulama"))
import MedyaBilesenUyumlulugu as checks
from MedyaBilesenleri import GROUPS


def runner_with_outputs(outputs):
    def run(command, **kwargs):
        name = Path(command[0]).name
        return subprocess.CompletedProcess(command, 0, outputs[name], "")
    return Mock(side_effect=run)


class CompatibilityTests(unittest.TestCase):
    def prepare(self, root, group):
        for name in GROUPS[group]["files"]:
            (Path(root) / name).write_bytes(b"not executable")

    def test_numeric_versions(self):
        self.assertEqual(checks.numeric_version("103.0"), (103, 0, 0, 0))
        self.assertEqual(checks.numeric_version("9.0.2"), (9, 0, 2, 0))
        for value in ("", "v103.0", "9.0-beta", "9", "9..1", "../9.0"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                checks.numeric_version(value)

    def test_ffmpeg_matching_pair(self):
        with tempfile.TemporaryDirectory() as root:
            self.prepare(root, "ffmpeg")
            runner = runner_with_outputs({
                "ffmpeg.exe": "ffmpeg version 9.0.2",
                "ffprobe.exe": "ffprobe version 9.0.1",
            })
            result = checks.check_compatibility("ffmpeg", root, runner=runner)
            self.assertEqual(result["status"], "compatible")
            self.assertEqual(runner.call_count, 2)
            self.assertTrue(all(c.kwargs["timeout"] == 10 for c in runner.call_args_list))
            self.assertTrue(all(c.kwargs["stdin"] is subprocess.DEVNULL for c in runner.call_args_list))
            self.assertTrue(all(c.kwargs["creationflags"] ==
                                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                                for c in runner.call_args_list))

    def test_ffmpeg_different_minor_refused(self):
        with tempfile.TemporaryDirectory() as root:
            self.prepare(root, "ffmpeg")
            runner = runner_with_outputs({
                "ffmpeg.exe": "ffmpeg version 9.0.2",
                "ffprobe.exe": "ffprobe version 8.1.1",
            })
            result = checks.check_compatibility("ffmpeg", root, runner=runner)
            self.assertEqual(result["status"], "version_mismatch")

    def test_mkvtoolnix_all_tools_must_match(self):
        with tempfile.TemporaryDirectory() as root:
            self.prepare(root, "mkvtoolnix")
            outputs = {
                "mkvmerge.exe": "mkvmerge v103.0 ('Title')",
                "mkvpropedit.exe": "mkvpropedit v103.0 ('Title')",
                "mkvextract.exe": "mkvextract v103.0 ('Title')",
            }
            self.assertEqual(checks.check_compatibility(
                "mkvtoolnix", root, runner=runner_with_outputs(outputs)
            )["status"], "compatible")
            outputs["mkvextract.exe"] = "mkvextract v102.0"
            self.assertEqual(checks.check_compatibility(
                "mkvtoolnix", root, runner=runner_with_outputs(outputs)
            )["status"], "version_mismatch")

    def test_7zip_requires_dll_and_version(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "7z.exe").write_bytes(b"fake")
            runner = runner_with_outputs({"7z.exe": "7-Zip 26.05 (x64)"})
            self.assertEqual(checks.check_compatibility(
                "7zip", root, runner=runner
            )["status"], "missing")
            runner.assert_not_called()
            (Path(root) / "7z.dll").write_bytes(b"fake")
            self.assertEqual(checks.check_compatibility(
                "7zip", root, runner=runner
            )["status"], "compatible")

    def test_minimum_version_policy(self):
        with tempfile.TemporaryDirectory() as root:
            self.prepare(root, "7zip")
            runner = runner_with_outputs({"7z.exe": "7-Zip 26.05"})
            self.assertEqual(checks.check_compatibility(
                "7zip", root, minimum_version="27.0", runner=runner
            )["status"], "too_old")
            self.assertEqual(checks.check_compatibility(
                "7zip", root, minimum_version="26.05", runner=runner
            )["status"], "compatible")

    def test_probe_invalid_output_fails_closed(self):
        with tempfile.TemporaryDirectory() as root:
            self.prepare(root, "ffmpeg")
            runner = runner_with_outputs({
                "ffmpeg.exe": "something unexpected",
                "ffprobe.exe": "ffprobe version 9.0.2",
            })
            self.assertEqual(checks.check_compatibility(
                "ffmpeg", root, runner=runner
            )["status"], "probe_failed")

    def test_probe_timeout_fails_closed(self):
        with tempfile.TemporaryDirectory() as root:
            self.prepare(root, "7zip")
            runner = Mock(side_effect=subprocess.TimeoutExpired("7z", 10))
            self.assertEqual(checks.check_compatibility(
                "7zip", root, runner=runner
            )["status"], "probe_failed")

    def test_invalid_group_rejected(self):
        with self.assertRaises(ValueError):
            checks.check_compatibility("../../rogue", ".")
        with self.assertRaises(ValueError):
            checks.check_compatibility("ffmpeg", ".", minimum_version="latest")
