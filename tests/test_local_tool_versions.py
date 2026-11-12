"""Unit tests for reporting the locally installed media-tool versions."""
import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "paketleme" / "AraclariHazirla.py"
spec = importlib.util.spec_from_file_location("mediasist_local_tools", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class LocalToolVersionTests(unittest.TestCase):
    def test_reports_actual_installed_version(self):
        result = subprocess.CompletedProcess(["7z", "i"], 0,
            stdout="7-Zip 26.05 (x64) : Copyright\n\n", stderr="")
        with patch.object(module.subprocess, "run", return_value=result) as runner:
            self.assertEqual(module.version_line(["7z", "i"]),
                             "7-Zip 26.05 (x64) : Copyright")
            self.assertEqual(runner.call_args.kwargs["timeout"], 20)

    def test_missing_version_is_an_error(self):
        result = subprocess.CompletedProcess(["ffmpeg", "-version"], 0,
            stdout="\n", stderr="")
        with patch.object(module.subprocess, "run", return_value=result):
            with self.assertRaises(RuntimeError):
                module.version_line(["ffmpeg", "-version"])

    def test_failed_tool_is_an_error(self):
        with patch.object(module.subprocess, "run",
                          side_effect=subprocess.CalledProcessError(1, "7z")):
            with self.assertRaises(subprocess.CalledProcessError):
                module.version_line(["7z", "i"])


if __name__ == "__main__":
    unittest.main()
