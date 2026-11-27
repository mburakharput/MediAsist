"""Create separate, reproducible ZIP bundles from already SHA-256 verified tools.

This never downloads anything, invokes installers, modifies installed apps,
or publishes releases. Output is a *candidate* for later independent review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import zipfile

GROUPS = ("ffmpeg", "mkvtoolnix", "7zip")
# These are reviewed version floors, not claims of current/latest availability.
MINIMUM_VERSIONS = {"ffmpeg": "9.0", "mkvtoolnix": "103.0", "7zip": "26.04"}
REQUIRED = {
    "ffmpeg": {"ffmpeg.exe", "ffprobe.exe", "LICENSE", "README.txt"},
    "mkvtoolnix": {"mkvmerge.exe", "mkvextract.exe", "mkvpropedit.exe", "COPYING.txt", "README.txt"},
    "7zip": {"7z.exe", "7z.dll", "License.txt", "readme.txt"},
}
MAX_FILES = 48
MAX_FILE_SIZE = 512 * 1024 * 1024
MAX_ARCHIVE_SIZE = 512 * 1024 * 1024
HEX = re.compile(r"[0-9a-f]{64}\Z")


class BundleError(ValueError):
    pass


def _absolute_without_reparse(path):
    """Return a normalized path only when no component is a link/junction."""
    candidate = Path(os.path.abspath(os.fspath(path)))
    current = Path(candidate.anchor)
    for part in candidate.parts[1:]:
        current = current / part
        if current.is_symlink() or (hasattr(current, "is_junction") and current.is_junction()):
            raise BundleError("Yol sembolik baglanti veya junction iceremez")
    return candidate


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _reviewed_members(root, manifest, group):
    files = manifest.get("files")
    if not isinstance(files, dict) or manifest.get("destination") != "paketleme/araclar":
        raise BundleError("Beklenmeyen dogrulanmis arac manifesti")
    # License subfolders from the reviewed manifest are flattened into safe
    # archive member names; the runtime ZIP installer accepts flat files only.
    names = {}
    for relative, digest in files.items():
        if not isinstance(relative, str) or not relative.startswith(group + "/"):
            continue
        suffix = relative.split("/", 1)[1]
        if (("\\" in suffix or ":" in suffix or
             any(part in ("", ".", "..") for part in suffix.split("/")) or
             ("/" in suffix and not (group == "mkvtoolnix"
                                     and suffix.startswith("licenses/")
                                     and suffix.count("/") == 1)))):
            raise BundleError("Guvenli olmayan arac manifest yolu")
        member = suffix.replace("/", "--")
        if member in names:
            raise BundleError("Cakisan arşiv dosyasi: " + member)
        names[member] = (relative, digest)
    if not REQUIRED[group].issubset(names) or not (1 <= len(names) <= MAX_FILES):
        raise BundleError("Eksik veya fazla bilesen kaydi: " + group)
    safe_names = set()
    selected = []
    tools_root = _absolute_without_reparse(root / manifest["destination"])
    for name, (relative, digest) in sorted(names.items()):
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", name)
                or name.casefold() in safe_names or not isinstance(digest, str)
                or not HEX.fullmatch(digest)):
            raise BundleError("Guvenli olmayan dosya adi veya ozet")
        safe_names.add(name.casefold())
        file = root / manifest["destination"] / relative
        # Reviewed inputs cannot contain symlinks/reparse-point directories.
        if not file.is_file() or file.is_symlink() or any(
                parent.is_symlink() for parent in (file.parent, *file.parents)
                if parent.is_relative_to(root)):
            raise BundleError("Eksik veya baglanti olan arac: " + relative)
        resolved = _absolute_without_reparse(file)
        if not resolved.is_relative_to(tools_root):
            raise BundleError("Arac paketin disinda: " + relative)
        if file.stat().st_size > MAX_FILE_SIZE or sha256_file(file) != digest:
            raise BundleError("SHA-256 veya boyut dogrulamasi basarisiz: " + relative)
        selected.append((name, file, digest))
    return selected


def build_bundles(root, output):
    """Produce separate candidate ZIPs. Output must not be inside the tool source."""
    root, output = _absolute_without_reparse(root), _absolute_without_reparse(output)
    tools_root = root / "paketleme" / "araclar"
    if output == tools_root or output.is_relative_to(tools_root):
        raise BundleError("Cikti kaynak arac dosyalarinin icine yazilamaz")
    config_path = root / "build-dependency.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    reviewed = {group: _reviewed_members(root, config, group) for group in GROUPS}
    output.mkdir(parents=True, exist_ok=True)
    records = {}
    for group, selected in reviewed.items():
        name = "MediAsist-" + group + "-reviewed.zip"
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(prefix="." + group + "-", suffix=".zip",
                                             dir=output, delete=False) as stream:
                temporary = Path(stream.name)
            with zipfile.ZipFile(temporary, "w", allowZip64=True) as archive:
                for member, file, digest in selected:
                    entry = zipfile.ZipInfo(member, date_time=(2020, 1, 1, 0, 0, 0))
                    entry.compress_type = zipfile.ZIP_DEFLATED
                    entry.external_attr = 0o100644 << 16
                    with file.open("rb") as src, archive.open(entry, "w") as target:
                        for block in iter(lambda: src.read(1024 * 1024), b""):
                            target.write(block)
            size = temporary.stat().st_size
            if size > MAX_ARCHIVE_SIZE:
                raise BundleError("Bilesen ZIP boyut sinirini asti")
            # Fail closed if input changes while being copied; verify candidate.
            with zipfile.ZipFile(temporary) as archive:
                for member, file, digest in selected:
                    if sha256_file(file) != digest:
                        raise BundleError("Kaynak dosya paketleme sirasinda degisti")
                    with archive.open(member) as input_stream:
                        copied = hashlib.sha256()
                        for block in iter(lambda: input_stream.read(1024 * 1024), b""):
                            copied.update(block)
                    if copied.hexdigest() != digest:
                        raise BundleError("Cikti dogrulamasi basarisiz")
            os.replace(temporary, output / name)
            temporary = None
            records[group] = {
                "filename": name, "sha256": sha256_file(output / name),
                "bytes": size, "minimum_version": MINIMUM_VERSIONS[group],
                "files": {member: digest for member, _, digest in selected},
            }
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    # Not a live download catalogue: no URL or auto-install capability.
    report = {"schema": 1, "status": "review_required",
              "note": "Offline candidate only; review sources, hashes and distribution URLs before enabling downloads.",
              "components": records}
    (output / "review-candidates.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    root = _absolute_without_reparse(args.root)
    output = args.output or root / "component-bundles"
    result = build_bundles(root, output)
    for group, detail in result["components"].items():
        print(f"{group}: {detail['filename']} ({detail['bytes']} bytes, SHA-256 {detail['sha256']})")
    print("Yayin yapilmadi. Dagitim katalog onayi ve Windows testi gerekli.")


if __name__ == "__main__":
    main()
