"""Safe verification and staging of small signed updates.

This module never executes or installs patch code. patch_runtime supplies the
rollback-capable bootstrap, delivered through a new full installer.
"""
import hashlib
import io
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path

from update_signature import verify

MAX_ARCHIVE = 32 * 1024 * 1024
MAX_FILE = 8 * 1024 * 1024
MAX_FILES = 32
_ALLOWED = re.compile(r"uygulama/[A-Za-z_][A-Za-z_0-9]*\.py\Z")


class PatchError(ValueError):
    pass


def verify_patch(config, manifest_bytes, signature_hex, archive_bytes):
    """Return validated file bytes; do not write or import anything."""
    if len(archive_bytes) > MAX_ARCHIVE or len(manifest_bytes) > 65536:
        raise PatchError("Yama boyutu izin verilen sınırı aşıyor.")
    try:
        signature = bytes.fromhex(signature_hex.strip())
        key = bytes.fromhex(config["signing_public_key"])
        def unique(pairs):
            result = {}
            for name, value in pairs:
                if name in result:
                    raise ValueError('Duplicate manifest field')
                result[name] = value
            return result
        manifest = json.loads(manifest_bytes.decode("ascii"), object_pairs_hook=unique)
    except (ValueError, TypeError, KeyError, UnicodeError) as exc:
        raise PatchError("Yama imzası veya kaydı okunamıyor.") from exc
    if not verify(key, manifest_bytes, signature):
        raise PatchError("Yama imzası doğrulanamadı.")
    if not isinstance(manifest, dict) or set(manifest) != {"schema", "app", "base_version", "version", "archive_sha256", "files"}:
        raise PatchError("Yama kaydı geçersiz.")
    if type(manifest["schema"]) is not int or manifest["schema"] != 1 or manifest["app"] != config["asset_prefix"]:
        raise PatchError("Yama uygulaması uyuşmuyor.")
    if manifest["base_version"] != config["version"] or not isinstance(manifest["version"], str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", manifest["version"]):
        raise PatchError("Yama temel sürümü uyuşmuyor.")
    if hashlib.sha256(archive_bytes).hexdigest() != manifest["archive_sha256"]:
        raise PatchError("Yama arşivi değiştirilmiş.")
    expected = manifest["files"]
    if not isinstance(expected, dict) or not 1 <= len(expected) <= MAX_FILES:
        raise PatchError("Yama dosya listesi geçersiz.")
    if any(not isinstance(path, str) or not _ALLOWED.fullmatch(path) or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) for path, digest in expected.items()):
        raise PatchError("Yama dosya yolu veya özeti geçersiz.")
    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as bundle:
            names = bundle.namelist()
            if len(names) != len(expected) or len(set(names)) != len(names) or set(names) != set(expected):
                raise PatchError("Yama içeriği beklenen dosyalarla eşleşmiyor.")
            if sum(info.file_size for info in bundle.infolist()) > MAX_ARCHIVE:
                raise PatchError("Yama açılmış boyut sınırını aşıyor.")
            result = {}
            for info in bundle.infolist():
                if info.is_dir() or info.file_size > MAX_FILE or info.flag_bits & 1:
                    raise PatchError("Yama içinde desteklenmeyen dosya var.")
                with bundle.open(info) as entry:
                    data = entry.read(MAX_FILE + 1)
                if len(data) != info.file_size or hashlib.sha256(data).hexdigest() != expected[info.filename]:
                    raise PatchError("Yama dosyası doğrulanamadı.")
                result[info.filename] = data
    except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
        raise PatchError("Yama arşivi okunamadı.") from exc
    return result

def stage_patch(config, manifest_bytes, signature_hex, archive_bytes):
    """Verify, then stage outside the installed application. Never activate here.

    The caller must pass this through a future trusted bootstrap that performs
    atomic activation and rollback. No existing files or user data are changed.
    """
    verified = verify_patch(config, manifest_bytes, signature_hex, archive_bytes)
    root = Path(tempfile.mkdtemp(prefix="mediassist-verified-patch-"))
    try:
        for relative, content in verified.items():
            destination = root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as stream:
                stream.write(content)
        return root
    except BaseException:
        shutil.rmtree(root)
        raise

