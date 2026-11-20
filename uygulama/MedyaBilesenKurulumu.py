"""Opt-in, hash-pinned ZIP component staging; not yet connected to the UI.

Production catalogue is intentionally empty until each vendor artifact and
every contained executable have been independently reviewed and pinned.
No automatic installation or machine-wide mutations are performed.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import urllib.request
from urllib.parse import urlsplit
import zipfile

from MedyaBilesenleri import GROUPS, component_root
from MedyaBilesenUyumlulugu import check_compatibility

# Never populate from network responses or user-editable settings.
from MedyaBilesenDagitim import PINNED_CATALOG
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
MAX_UNPACKED_BYTES = 1024 * 1024 * 1024
MAX_FILES = 48
APPROVED_HOSTS = frozenset({"www.gyan.dev", "mkvtoolnix.download",
                            "downloads.sourceforge.net"})
RELEASE_PREFIX = "/mburakharput/uygulama-guncellemeleri/releases/download/"
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_MARKER = ".mediasist-managed.json"


class ComponentInstallError(RuntimeError):
    pass


def _approved_url(url, *, redirect=False):
    if not isinstance(url, str):
        return False
    try:
        u = urlsplit(url)
        host = (u.hostname or "").lower()
        if (u.scheme != "https" or u.username or u.password or
                u.port not in (None, 443) or u.fragment or not u.path):
            return False
        if redirect and host in {"release-assets.githubusercontent.com",
                                 "objects.githubusercontent.com"}:
            return True  # GitHub asset transfer may use signed URL query.
        if u.query or not u.path.lower().endswith(".zip"):
            return False
        if host == "github.com":
            suffix = u.path.removeprefix(RELEASE_PREFIX)
            if not u.path.startswith(RELEASE_PREFIX):
                return False
            segments = suffix.split("/")
            return (len(segments) == 2 and all(segments)
                    and re.fullmatch(r"[A-Za-z0-9._-]{1,120}", segments[0]) is not None
                    and re.fullmatch(r"[A-Za-z0-9._-]{1,160}\.zip", segments[1], re.I) is not None)
        return host in APPROVED_HOSTS or host.endswith(".dl.sourceforge.net")
    except ValueError:
        return False


class _RestrictedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, url):
        if not _approved_url(url, redirect=True):
            raise ComponentInstallError("Onaysiz indirme yonlendirmesi")
        return super().redirect_request(request, response, code, message, headers, url)


def _open(url):
    if not _approved_url(url):
        raise ComponentInstallError("Onaysiz indirme adresi")
    opener = urllib.request.build_opener(_RestrictedRedirect())
    return opener.open(urllib.request.Request(
        url, headers={"User-Agent": "MediAsist-component-staging"}), timeout=90)


def _validate_plan(group, plan, *, local=False):
    if group not in GROUPS or not isinstance(plan, dict):
        raise ComponentInstallError("Bilinmeyen bilesen veya katalog kaydi")
    url = plan.get("url")
    files = plan.get("files")
    if (not local and not _approved_url(url)) or not isinstance(files, dict):
        raise ComponentInstallError("Kaynak veya dosya listesi gecersiz")
    if not _HEX.fullmatch(str(plan.get("sha256", ""))):
        raise ComponentInstallError("Arsiv SHA-256 eksik veya gecersiz")
    if not (1 <= len(files) <= MAX_FILES):
        raise ComponentInstallError("Beklenen dosya listesi gecersiz")
    required = set(GROUPS[group]["files"])
    if not required.issubset(files):
        raise ComponentInstallError("Gerekli medya araclari katalogda eksik")
    folded = set()
    for name, digest in files.items():
        if (not isinstance(name, str) or name in (".", "..") or
                name.startswith(".") or
                not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", name) or
                name.casefold() in folded or not _HEX.fullmatch(str(digest))):
            raise ComponentInstallError("Guvenli olmayan dosya adi veya SHA-256")
        folded.add(name.casefold())
    if not isinstance(plan.get("minimum_version"), str):
        raise ComponentInstallError("Asgari surum belirtilmeli")
    return files


def _managed_destination(destination, group=None):
    """Only replace an untouched, exclusively MediAsist-owned directory."""
    if destination.is_symlink():
        return False
    if not destination.exists():
        return True
    if not destination.is_dir():
        return False
    marker = destination / _MARKER
    if marker.is_symlink() or not marker.is_file():
        return False
    try:
        value = json.loads(marker.read_text(encoding="utf-8"))
        files = value["files"]
        if (value.get("schema") != 1 or value.get("managed_by") != "MediAsist"
                or (group is not None and value.get("component") != group)
                or not isinstance(files, dict)
                or (group is not None and
                    not set(GROUPS[group]["files"]).issubset(files))):
            return False
        if {p.name for p in destination.iterdir()} != set(files) | {_MARKER}:
            return False
        for name, expected in files.items():
            if (not isinstance(name, str) or not re.fullmatch(
                    r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", name)
                    or not _HEX.fullmatch(str(expected))):
                return False
            target = destination / name
            if target.is_symlink() or not target.is_file():
                return False
            if hashlib.sha256(target.read_bytes()).hexdigest() != expected:
                return False
        return True
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def install_component(group, *, approved=False, root=None, catalog=None,
                      opener=None, validator=None, archive_path=None):
    """Stage a reviewed ZIP into a private owned directory after explicit approval.

    `root`, `catalog`, `opener` and `validator` are injectable test seams;
    production callers use defaults. The routine never installs to Program Files.
    """
    if not approved:
        raise PermissionError("Bilesen kurulumu icin kullanici onayi gerekli")
    catalog = PINNED_CATALOG if catalog is None else catalog
    plan = catalog.get(group)
    files = _validate_plan(group, plan, local=archive_path is not None)
    base = component_root() if root is None else Path(root)
    if base.is_symlink():
        raise ComponentInstallError("Bilesen kok dizini baglanti olamaz")
    base.mkdir(parents=True, exist_ok=True)
    if base.is_symlink():
        raise ComponentInstallError("Bilesen kok dizini baglanti olamaz")
    destination = base / group
    if not _managed_destination(destination, group):
        raise ComponentInstallError("Yonetilmeyen mevcut bilesen degistirilemez")
    reader = _open if opener is None else opener
    if archive_path is not None:
        selected = Path(archive_path)
        if selected.is_symlink() or not selected.is_file() or selected.stat().st_size > MAX_DOWNLOAD_BYTES:
            raise ComponentInstallError('Secilen ZIP guvenli bir yerel dosya degil')
        reader = lambda ignored: selected.open('rb')
    validator = check_compatibility if validator is None else validator
    with tempfile.TemporaryDirectory(prefix=".mediasist-stage-", dir=base) as tmp:
        stage = Path(tmp)
        archive = stage / "download.zip"
        total = 0
        digest = hashlib.sha256()
        with reader(plan.get("url")) as response, archive.open("xb") as output:
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                total += len(block)
                if total > MAX_DOWNLOAD_BYTES:
                    raise ComponentInstallError("Indirme boyut siniri asildi")
                digest.update(block)
                output.write(block)
        if digest.hexdigest() != plan["sha256"]:
            raise ComponentInstallError("Arsiv SHA-256 eslesmiyor")
        extracted = stage / "verified"
        extracted.mkdir()
        with zipfile.ZipFile(archive) as package:
            entries = package.infolist()
            if len(entries) != len(files):
                raise ComponentInstallError("Arsivde beklenmeyen dosya var")
            names = set()
            size = 0
            for entry in entries:
                name = entry.filename
                if (name not in files or name.casefold() in names or entry.is_dir() or
                        stat.S_IFMT(entry.external_attr >> 16) == stat.S_IFLNK):
                    raise ComponentInstallError("Arsivde gecersiz veya tekrarlanan dosya")
                names.add(name.casefold())
                size += entry.file_size
                if size > MAX_UNPACKED_BYTES:
                    raise ComponentInstallError("Acilarak buyuyen arsiv boyut sinirini asti")
                actual = hashlib.sha256()
                with package.open(entry) as src, (extracted / name).open("xb") as dst:
                    written = 0
                    for chunk in iter(lambda: src.read(1024 * 1024), b""):
                        written += len(chunk)
                        if written > entry.file_size or written > MAX_UNPACKED_BYTES:
                            raise ComponentInstallError("Arsivde hatali boyut")
                        actual.update(chunk)
                        dst.write(chunk)
                if written != entry.file_size or actual.hexdigest() != files[name]:
                    raise ComponentInstallError("Bilesen dosyasi SHA-256 eslesmiyor")
        result = validator(group, extracted, minimum_version=plan["minimum_version"])
        if not isinstance(result, dict) or result.get("status") != "compatible":
            raise ComponentInstallError("Hazirlanan bilesen uyumlu degil")
        (extracted / _MARKER).write_text(json.dumps({
            "schema": 1, "managed_by": "MediAsist", "component": group,
            "archive_sha256": plan["sha256"], "files": files,
        }, sort_keys=True), encoding="utf-8")
        backup = stage / "previous"
        had_previous = destination.exists()
        if had_previous:
            os.replace(destination, backup)
        try:
            os.replace(extracted, destination)
        except BaseException:
            if had_previous and not destination.exists():
                os.replace(backup, destination)
            raise
        return {"component": group, "status": "installed", "version": result["version"],
                "directory": str(destination)}

def install_local_reviewed(group, zip_path, *, approved=False, root=None,
                           validator=None):
    """Import a user-selected local ZIP using only shipped reviewed file hashes.

    The ZIP checksum is recorded for audit, but trust derives from every
    *embedded* pinned file SHA-256, not an attacker-selected archive hash.
    """
    if not approved:
        raise PermissionError("Yerel bilesen kurulumu icin kullanici onayi gerekli")
    from MedyaBilesenPinleri import PINNED_FILES, MINIMUM_VERSION
    if group not in PINNED_FILES:
        raise ComponentInstallError("Bilinmeyen medya bileseni")
    source = Path(zip_path)
    if (source.suffix.lower() != ".zip" or source.is_symlink()
            or not source.is_file() or source.stat().st_size > MAX_DOWNLOAD_BYTES):
        raise ComponentInstallError("Secilen ZIP dosyasi gecersiz")
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    plan = {"sha256": digest.hexdigest(), "files": PINNED_FILES[group],
            "minimum_version": MINIMUM_VERSION[group]}
    return install_component(group, approved=True, root=root,
                             catalog={group: plan}, validator=validator,
                             archive_path=source)
