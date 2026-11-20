"""Build a *candidate* hard-pinned download catalogue from reviewed ZIP files.

Only an explicit --output may write the Python catalogue; the operator must
verify upload/published asset URLs in the designated release repository before
shipping it. Never auto-publish assets, sign updates, or edit user data.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uygulama"))
from MedyaBilesenPinleri import PINNED_FILES, MINIMUM_VERSION

RELEASE = "https://github.com/mburakharput/uygulama-guncellemeleri/releases/download/"
TAG = re.compile(r"[A-Za-z0-9._-]{1,120}\Z")
MAX_ARCHIVE = 512 * 1024 * 1024
MAX_FILE = 512 * 1024 * 1024


class CatalogueError(ValueError):
    pass


def file_hash(file):
    digest = hashlib.sha256()
    with Path(file).open("rb") as src:
        for block in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_archive(path, files):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_ARCHIVE:
        raise CatalogueError("Unsafe or oversized reviewed ZIP")
    names = set()
    with zipfile.ZipFile(path) as archive:
        if len(archive.infolist()) != len(files):
            raise CatalogueError("Unexpected archive member count")
        for info in archive.infolist():
            name = info.filename
            if (name not in files or name.casefold() in names or info.is_dir()
                    or stat.S_IFMT(info.external_attr >> 16) == stat.S_IFLNK
                    or info.file_size > MAX_FILE):
                raise CatalogueError("Unsafe or unexpected ZIP member")
            names.add(name.casefold())
            digest = hashlib.sha256()
            with archive.open(info) as stream:
                total = 0
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    total += len(block)
                    if total > MAX_FILE or total > info.file_size:
                        raise CatalogueError("Archive expansion limit exceeded")
                    digest.update(block)
            if total != info.file_size or digest.hexdigest() != files[name]:
                raise CatalogueError("Reviewed member SHA-256 mismatch: " + name)


def produce(directory, tag, output):
    if not TAG.fullmatch(tag) or tag in (".", ".."):
        raise CatalogueError("Invalid release tag")
    directory, output = Path(directory).resolve(), Path(output).resolve()
    if output.is_relative_to(directory):
        raise CatalogueError("Catalogue must not be placed inside release ZIP folder")
    catalogue = {}
    for group, files in PINNED_FILES.items():
        filename = "MediAsist-" + group + "-reviewed.zip"
        file = directory / filename
        check_archive(file, files)
        catalogue[group] = {
            "url": RELEASE + tag + "/" + filename,
            "sha256": file_hash(file),
            "files": files,
            "minimum_version": MINIMUM_VERSION[group],
        }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        '"""Reviewed release ZIP pins; ship only after all URLs are published and verified."""\n'
        + "PINNED_CATALOG = " + repr(catalogue) + "\n",
        encoding="utf-8",
    )
    return catalogue


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundles-dir", type=Path, required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = produce(args.bundles_dir, args.tag, args.output)
    print("Catalogue candidate generated:", args.output)
    print("Review published asset URLs and hashes before compiling the application.")
    print(json.dumps({key: {"url": entry["url"], "sha256": entry["sha256"]}
                      for key, entry in report.items()}, indent=2))


if __name__ == "__main__":
    main()
