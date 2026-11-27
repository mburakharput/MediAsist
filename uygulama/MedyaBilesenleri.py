"""Read-only discovery of external media components for a future lightweight setup.

No network access, installs, registry writes or changes to existing tool resolution.
Only complete tool groups count as ready. A candidate is probed with a bounded
version command; seeing an .exe on disk alone does not establish compatibility.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess

GROUPS = {
    "ffmpeg": {
        "files": ("ffmpeg.exe", "ffprobe.exe"),
        "probe": "ffmpeg.exe",
        "args": ("-version",),
        "version_pattern": r"(?im)^ffmpeg version\s+([^\s]+)",
    },
    "mkvtoolnix": {
        "files": ("mkvmerge.exe", "mkvpropedit.exe", "mkvextract.exe"),
        "probe": "mkvmerge.exe",
        "args": ("--version",),
        "version_pattern": r"(?im)^mkvmerge\s+v?([^\s]+)",
    },
    "7zip": {
        "files": ("7z.exe", "7z.dll"),
        "probe": "7z.exe",
        "args": ("i",),
        "version_pattern": r"(?im)^7-Zip\s+([^\s]+)",
    },
}
_PROGRAM_SUBDIR = {"ffmpeg": "ffmpeg", "mkvtoolnix": "MKVToolNix", "7zip": "7-Zip"}
_BIN_SUBDIR = {"ffmpeg": "bin", "mkvtoolnix": "", "7zip": ""}


def component_root(env=None):
    """MediAsist-owned user component directory; never install into Program Files."""
    env = os.environ if env is None else env
    base = env.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    return Path(base) / "MediAsist" / "components"


def candidate_directories(group, *, env=None, which=None):
    """Return ordered, deduplicated candidates without changing the computer."""
    if group not in GROUPS:
        raise ValueError("Bilinmeyen medya bileseni: " + str(group))
    env = os.environ if env is None else env
    which = shutil.which if which is None else which
    candidates = [component_root(env) / group]
    for key in ("ProgramFiles", "ProgramFiles(x86)"):
        if env.get(key):
            candidates.append(Path(env[key]) / _PROGRAM_SUBDIR[group] / _BIN_SUBDIR[group])
    executable = GROUPS[group]["probe"]
    located = which(executable) or which(executable.removesuffix(".exe"))
    if located:
        candidates.append(Path(located).parent)
    result, seen = [], set()
    for candidate in candidates:
        normalized = os.path.normcase(str(candidate.resolve(strict=False))).casefold()
        if normalized not in seen:
            seen.add(normalized)
            result.append(candidate)
    return result


def inspect_component(group, *, directories=None, runner=None):
    """Probe complete installations, never download or launch an installer."""
    if group not in GROUPS:
        raise ValueError("Bilinmeyen medya bileseni: " + str(group))
    spec = GROUPS[group]
    runner = subprocess.run if runner is None else runner
    directories = candidate_directories(group) if directories is None else directories
    observations = []
    for folder in directories:
        folder = Path(folder)
        binaries = {name: folder / name for name in spec["files"]}
        missing = [name for name, file in binaries.items() if not file.is_file()]
        if missing:
            observations.append({"directory": str(folder), "missing": missing})
            continue
        try:
            result = runner(
                [str(binaries[spec["probe"]]), *spec["args"]],
                stdin=subprocess.DEVNULL,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=10, check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            output = result.stdout + "\n" + result.stderr
            match = re.search(spec["version_pattern"], output)
            if match is None:
                raise ValueError("Surum bicimi taninamadi")
            return {
                "component": group, "status": "ready", "version": match.group(1),
                "directory": str(folder),
                "tools": {key: str(value) for key, value in binaries.items()},
            }
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            observations.append({"directory": str(folder), "error": type(exc).__name__})
    return {
        "component": group, "status": "missing_or_incompatible",
        "version": None, "directory": None, "tools": {}, "candidates": observations,
    }


def scan_components(*, directory_map=None, runner=None):
    """Diagnostic inventory; integration with runtime resolver comes later."""
    return {
        group: inspect_component(
            group,
            directories=(directory_map.get(group) if directory_map is not None else None),
            runner=runner,
        )
        for group in GROUPS
    }
