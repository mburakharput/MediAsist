"""Read-only consistency checks for discovered media components.

No downloads, installs, PATH mutations or automatic trust decisions.
This module is intentionally not wired into the packaged runtime yet.
"""
import re
import subprocess
from pathlib import Path

from MedyaBilesenleri import GROUPS

_PROBES = {
    "ffmpeg": (
        ("ffmpeg.exe", ("-version",), r"^ffmpeg version\s+(\d+(?:\.\d+){1,3})(?:\b|$)"),
        ("ffprobe.exe", ("-version",), r"^ffprobe version\s+(\d+(?:\.\d+){1,3})(?:\b|$)"),
    ),
    "mkvtoolnix": (
        ("mkvmerge.exe", ("--version",), r"^mkvmerge\s+v?(\d+(?:\.\d+){1,3})(?:\b|$)"),
        ("mkvpropedit.exe", ("--version",), r"^mkvpropedit\s+v?(\d+(?:\.\d+){1,3})(?:\b|$)"),
        ("mkvextract.exe", ("--version",), r"^mkvextract\s+v?(\d+(?:\.\d+){1,3})(?:\b|$)"),
    ),
    "7zip": (
        ("7z.exe", ("i",), r"^7-Zip\s+(\d+(?:\.\d+){1,3})(?:\b|$)"),
    ),
}

def numeric_version(value):
    """Only dotted numeric versions, without prerelease text or guesses."""
    if not isinstance(value, str) or not re.fullmatch(r"\d+(?:\.\d+){1,3}", value):
        raise ValueError("Surum bicimi gecersiz")
    numbers = tuple(int(part) for part in value.split("."))
    return numbers + (0,) * (4 - len(numbers))


def compatible_family(group, versions):
    """Require matching FFmpeg minor or identical MKVToolNix tool versions."""
    if group == "ffmpeg":
        return len(versions) == 2 and all(v[:2] == versions[0][:2] for v in versions)
    if group == "mkvtoolnix":
        return len(versions) == 3 and all(v == versions[0] for v in versions)
    if group == "7zip":
        return len(versions) == 1
    raise ValueError("Bilinmeyen medya bileseni")


def check_compatibility(group, folder, *, minimum_version=None, runner=None):
    """Inspect a complete group, without installing or altering any files.

    Version consistency is not authenticity. Future installation must independently
    authenticate the publisher and hash before trusting downloaded executables.
    """
    if group not in GROUPS:
        raise ValueError("Bilinmeyen medya bileseni")
    required_minimum = numeric_version(minimum_version) if minimum_version is not None else None
    runner = subprocess.run if runner is None else runner
    folder = Path(folder)
    missing = [name for name in GROUPS[group]["files"] if not (folder / name).is_file()]
    if missing:
        return {"status": "missing", "missing": missing, "version": None}
    observed = {}
    for filename, args, pattern in _PROBES[group]:
        try:
            response = runner(
                [str(folder / filename), *args],
                stdin=subprocess.DEVNULL,
                capture_output=True, text=True, encoding="utf-8",
                errors="replace", check=True, timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            output = response.stdout + "\n" + response.stderr
            match = re.search(pattern, output, re.IGNORECASE | re.MULTILINE)
            if match is None:
                raise ValueError("Surum okunamadi")
            observed[filename] = match.group(1)
        except (OSError, subprocess.SubprocessError, ValueError):
            return {"status": "probe_failed", "version": None, "tool": filename}
    parsed = [numeric_version(value) for value in observed.values()]
    if not compatible_family(group, parsed):
        return {"status": "version_mismatch", "version": None, "tool_versions": observed}
    version = next(iter(observed.values()))
    if required_minimum is not None and numeric_version(version) < required_minimum:
        return {"status": "too_old", "version": version, "minimum_version": minimum_version}
    return {
        "status": "compatible", "version": version,
        "tool_versions": observed, "directory": str(folder),
    }
