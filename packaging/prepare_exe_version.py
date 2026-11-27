"""Prepare MediAsist version metadata for a source-only Windows EXE build.

This helper performs no installation, signing, networking or Inno Setup work.
The PowerShell build script restores source configuration files afterward.
"""
from __future__ import annotations
import json
from pathlib import Path
import re
import sys
import hashlib

VERSION = re.compile(r"(?:0|[1-9][0-9]{0,3})(?:\.(?:0|[1-9][0-9]{0,3})){2,3}\Z")


def validate_version(value):
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        raise ValueError("Surum X.Y.Z veya X.Y.Z.W biciminde sayisal olmali (ornegin 1.0.0)")
    parts = [int(item) for item in value.split(".")]
    if len(parts) not in (3, 4) or any(item > 65535 for item in parts):
        raise ValueError("Windows EXE surumunun her alani 0 ile 65535 arasinda olmali")
    return tuple(parts + [0] * (4 - len(parts)))


def prepare(root, version, version_resource):
    root = Path(root).resolve()
    version_resource = Path(version_resource).resolve()
    numbers = validate_version(version)
    config_path = root / "release-config.json"
    update_path = root / "uygulama" / "update_config.py"
    manifest_path = root / "paketleme" / "surum.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if config.get("asset_prefix") != "MediAsist" or not config.get("signing_public_key"):
        raise ValueError("MediAsist yayin kimligi veya imza guveni eksik")
    config["version"] = version
    update_path.write_text("CONFIG = " + repr(config) + "\n", encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["version"] = version
    manifest["sources"] = {
        item.relative_to(root).as_posix(): hashlib.sha256(item.read_bytes()).hexdigest()
        for item in sorted((root / "uygulama").rglob("*.py"))
        if "__pycache__" not in item.parts
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    def numeric(parts):
        return ", ".join(str(x) for x in parts)
    def quote(value):
        return repr(value)
    resource = (
        "VSVersionInfo(\n"
        "  ffi=FixedFileInfo(filevers=("+numeric(numbers)+"), prodvers=("+numeric(numbers)+"),\n"
        "    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),\n"
        "  kids=[StringFileInfo([StringTable('040904B0', [\n"
        "    StringStruct('CompanyName', 'mburakharput'),\n"
        "    StringStruct('FileDescription', 'MediAsist'),\n"
        "    StringStruct('FileVersion', "+quote(version)+"),\n"
        "    StringStruct('ProductName', 'MediAsist'),\n"
        "    StringStruct('ProductVersion', "+quote(version)+")\n"
        "  ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n"
    )
    version_resource.parent.mkdir(parents=True, exist_ok=True)
    version_resource.write_text(resource, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("Kullanim: prepare_exe_version.py PROJE_KOKU SURUM KAYNAK_DOSYA")
    try:
        prepare(sys.argv[1], sys.argv[2], sys.argv[3])
    except (ValueError, OSError, KeyError) as exc:
        raise SystemExit("Surum hazirlanamadi: " + str(exc)) from exc
