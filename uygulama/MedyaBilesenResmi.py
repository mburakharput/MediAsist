"""Install directly from pinned official 7z archives, never run their installers.

All downloaded bytes and extracted staging are private and deleted on completion.
Only files whose hashes match the reviewed application manifest can be installed.
"""
from __future__ import annotations
import hashlib
import io
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
import re
import subprocess
import tempfile
import urllib.request
import zipfile

from MedyaBilesenleri import GROUPS, component_root
from MedyaBilesenPinleri import PINNED_FILES, MINIMUM_VERSION
from MedyaBilesenKurulumu import (
    ComponentInstallError, MAX_DOWNLOAD_BYTES, MAX_UNPACKED_BYTES,
    install_component,
)

# Exact reviewed official release archives; no dynamic "latest" URLs.
OFFICIAL = {
    "ffmpeg": {
        "url": "https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.0.2-full_build.7z",
        "sha256": "f0e46253c70dfe902bac915dfb4224f0cf1b7c6eeab9da2ccc9a5581f9a71b13",
    },
    "mkvtoolnix": {
        "url": "https://mkvtoolnix.download/windows/releases/103.0/mkvtoolnix-64-bit-103.0.7z",
        "sha256": "01d76dbfdbd5615d9e02f69b0710d1429a902d47a98c8eee33bd884c4fcb3cbf",
    },
    "7zip": {
        "url": "https://downloads.sourceforge.net/project/sevenzip/7-Zip/26.04/7z2604-extra.7z",
        "sha256": "dc4b11d3399db18b063630137145f5585d8f7ac847bf3639bd1185d7d1f7cee0",
    },
}

# Official standalone 7-Zip console (supports BCJ2; never installed).
# SHA-256 published with 7-Zip 26.04 on SourceForge.
EXTRACTOR = {
    "url": "https://downloads.sourceforge.net/project/sevenzip/7-Zip/26.04/7zr.exe",
    "sha256": "256feca8e274e5da655e2a284fabafd9f554365eb164862089dacd4e8276d282",
}

def official_archive_url(url):
    """Only allow pinned archive links, not caller-supplied URLs."""
    return url == EXTRACTOR["url"] or any(url == plan["url"] for plan in OFFICIAL.values())


class _OfficialRedirect(urllib.request.HTTPRedirectHandler):
    """Allow only the known official hosts and their controlled mirrors."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            u = urlsplit(newurl)
            host = (u.hostname or "").lower()
            allowed = (
                host in {"www.gyan.dev", "mkvtoolnix.download",
                         "downloads.sourceforge.net", "sourceforge.net"}
                or host.endswith(".dl.sourceforge.net")
            )
            if (u.scheme != "https" or not allowed or u.username or
                    u.password or u.port not in (None, 443)):
                raise ComponentInstallError("Resmi indirme adresinden guvensiz yonlendirme")
        except ValueError as exc:
            raise ComponentInstallError("Gecersiz resmi indirme yonlendirmesi") from exc
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(url, target, expected, *, opener=None):
    if not official_archive_url(url):
        raise ComponentInstallError("Onaysiz resmi indirme adresi")
    fetch = (urllib.request.build_opener(_OfficialRedirect()).open
             if opener is None else opener)
    digest = hashlib.sha256()
    size = 0
    with fetch(urllib.request.Request(url, headers={
            "User-Agent": "MediAsist-official-media-component"}), timeout=90) as response, \
            Path(target).open("xb") as output:
        while block := response.read(1024 * 1024):
            size += len(block)
            if size > MAX_DOWNLOAD_BYTES:
                raise ComponentInstallError("Resmi arsiv boyut sinirini asti")
            output.write(block)
            digest.update(block)
    if size == 0 or digest.hexdigest() != expected:
        raise ComponentInstallError("Resmi arsiv SHA-256 eslesmiyor")


def _member_match(group, name, expected):
    """Select only reviewed members; avoid similarly named x86/other files."""
    parts = PurePosixPath(name.replace("\\", "/")).parts
    if (not parts or name.startswith(("/", "\\")) or
            any(p in (".", "..") or ":" in p for p in parts)):
        return False
    target = expected.replace("--", "/")
    candidate = "/".join(parts).casefold()
    suffix = "/" + target.casefold()
    if group == "ffmpeg" and target.lower().endswith(".exe"):
        suffix = "/bin/" + target.casefold()
    if group == "mkvtoolnix" and target.startswith("licenses/"):
        suffix = "/doc/" + target.casefold()
    if group == "mkvtoolnix" and target in ("COPYING.txt", "README.txt"):
        suffix = "/doc/" + target.casefold()
    if group == "7zip" and target.lower() in ("7z.exe", "7z.dll"):
        return candidate == "x64/" + target.lower() or candidate.endswith("/x64/" + target.lower())
    return candidate == target.casefold() or candidate.endswith(suffix)


def _unpack_reviewed(source, output, group, *, extractor=None):
    """Select safe members and expand with authenticated 7zr (BCJ2 compatible).

    py7zr reads metadata only: its decoder does not support vendor BCJ2 streams.
    All processes finish before temporary files are deleted on Windows.
    """
    import py7zr
    pins = PINNED_FILES[group]
    folder = Path(output)
    folder.mkdir(parents=True, exist_ok=False)
    with py7zr.SevenZipFile(source, "r") as archive:
        available = archive.getnames()
        matched = {}
        for name in pins:
            choices = [path for path in available if _member_match(group, path, name)]
            if len(choices) != 1:
                raise ComponentInstallError("Resmi arsivde gerekli dosya eksik veya belirsiz: " + name)
            matched[name] = choices[0]
        if len(set(matched.values())) != len(matched):
            raise ComponentInstallError("Tekrarlanan resmi arsiv uyeleri")
    # Never run a Windows installer or an unknown executable: 7zr is the
    # hash-pinned official portable extractor, downloaded into owned staging.
    utility = folder.parent / "7zr.exe"
    _download(EXTRACTOR["url"], utility, EXTRACTOR["sha256"])
    args = [str(utility), "x", str(Path(source).resolve()),
            "-o" + str(folder.resolve()), "-y", "--", *matched.values()]
    try:
        outcome = subprocess.run(
            args, shell=False, cwd=str(folder.parent),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ComponentInstallError("Dogrulanmis 7-Zip arsiv acma islemi basarisiz") from exc
    if outcome.returncode != 0:
        raise ComponentInstallError(
            "Dogrulanmis 7-Zip arsivi acilamadi (kod: " + str(outcome.returncode) + ")"
        )
    collected = {}
    size = 0
    for name, member in matched.items():
        extracted = folder.joinpath(*PurePosixPath(member.replace("\\\\", "/")).parts)
        if (extracted.is_symlink() or not extracted.is_file()
                or not extracted.resolve().is_relative_to(folder.resolve())):
            raise ComponentInstallError("Resmi arsiv guvenli olmayan dosya iceriyor")
        size += extracted.stat().st_size
        if size > MAX_UNPACKED_BYTES:
            raise ComponentInstallError("Cikartilan dosyalar siniri asti")
        digest = hashlib.sha256(extracted.read_bytes()).hexdigest()
        if digest != pins[name]:
            raise ComponentInstallError("Resmi arsiv dosyasi SHA-256 eslesmiyor: " + name)
        collected[name] = extracted
    return collected


def install_official(group, *, approved=False, root=None, opener=None,
                     unpacker=None, validator=None):
    """Opt-in official source download, private installation, disposable archives."""
    if not approved:
        raise PermissionError("Bilesen indirmek icin kullanici onayi gerekli")
    if group not in OFFICIAL or group not in GROUPS:
        raise ComponentInstallError("Bilinmeyen medya bileseni")
    base = component_root() if root is None else Path(root)
    if base.is_symlink():
        raise ComponentInstallError("Bilesen kok klasoru baglanti olamaz")
    base.mkdir(parents=True, exist_ok=True)
    plan = OFFICIAL[group]
    with tempfile.TemporaryDirectory(prefix=".mediasist-official-", dir=base) as temp:
        stage = Path(temp)
        archive = stage / "official.7z"
        _download(plan["url"], archive, plan["sha256"], opener=opener)
        selected = (_unpack_reviewed(archive, stage / "extract", group)
                    if unpacker is None else unpacker(archive, stage / "extract", group))
        if set(selected) != set(PINNED_FILES[group]):
            raise ComponentInstallError("Resmi pakette eksik dogrulanmis dosya")
        normalized = stage / "reviewed.zip"
        with zipfile.ZipFile(normalized, "w", compression=zipfile.ZIP_DEFLATED) as package:
            for name, source in sorted(selected.items()):
                package.write(source, name)
        digest = hashlib.sha256(normalized.read_bytes()).hexdigest()
        pinned_plan = {"sha256": digest, "files": PINNED_FILES[group],
                       "minimum_version": MINIMUM_VERSION[group]}
        return install_component(
            group, approved=True, root=base, archive_path=normalized,
            catalog={group: pinned_plan}, validator=validator)
