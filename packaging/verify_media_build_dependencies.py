"""Fail build before PyInstaller if the media extractor cannot be bundled."""
from __future__ import annotations

import importlib
from importlib import metadata
import sys

REQUIRED = {"pyinstaller": "6.22.3", "py7zr": "1.1.4"}


def verify(get_version=None, importer=None):
    get_version = metadata.version if get_version is None else get_version
    importer = importlib.import_module if importer is None else importer
    failures = []
    for package, version in REQUIRED.items():
        try:
            found = get_version(package)
            if found != version:
                failures.append(f"{package}: expected {version}, found {found}")
        except metadata.PackageNotFoundError:
            failures.append(f"{package}: not installed (expected {version})")
    for module in ("PyInstaller", "py7zr", "py7zr.py7zr"):
        try:
            importer(module)
        except (ImportError, OSError, RuntimeError) as exc:
            failures.append(f"{module}: import failed ({type(exc).__name__})")
    if failures:
        raise RuntimeError(
            "Build dependencies are incomplete:\n" + "\n".join(failures)
            + "\nRun: py -3 -m pip install -r requirements-build.txt"
        )
    return True


if __name__ == "__main__":
    try:
        verify()
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    print("Media ZIP/7z build dependencies verified.")
