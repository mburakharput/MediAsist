"""Resolve bundled tools or checked external groups in a lightweight build.

Legacy full builds preserve private-only behavior. Lightweight *frozen* builds
may use complete, version-compatible installations already on the computer.
This is not a download or installation module.
"""
import json
import os
import shutil
import sys
from pathlib import Path
from Yollar import KAYNAK_KLASORU, ANA_KLASOR

BUNDLED_ROOT = KAYNAK_KLASORU / 'araclar' if getattr(sys, 'frozen', False) else ANA_KLASOR / 'paketleme' / 'araclar'
LAYOUT = {
    'ffmpeg': ('ffmpeg', 'ffmpeg.exe'),
    'ffprobe': ('ffmpeg', 'ffprobe.exe'),
    'mkvmerge': ('mkvtoolnix', 'mkvmerge.exe'),
    'mkvpropedit': ('mkvtoolnix', 'mkvpropedit.exe'),
    'mkvextract': ('mkvtoolnix', 'mkvextract.exe'),
    '7z': ('7zip', '7z.exe'),
}
GROUP = {
    'ffmpeg': 'ffmpeg', 'ffprobe': 'ffmpeg',
    'mkvmerge': 'mkvtoolnix', 'mkvpropedit': 'mkvtoolnix',
    'mkvextract': 'mkvtoolnix', '7z': '7zip',
}
SYSTEM_LOCATIONS = {
    'mkvmerge': [r'C:\Program Files\MKVToolNix\mkvmerge.exe', r'C:\Program Files (x86)\MKVToolNix\mkvmerge.exe'],
    'mkvpropedit': [r'C:\Program Files\MKVToolNix\mkvpropedit.exe', r'C:\Program Files (x86)\MKVToolNix\mkvpropedit.exe'],
    'mkvextract': [r'C:\Program Files\MKVToolNix\mkvextract.exe', r'C:\Program Files (x86)\MKVToolNix\mkvextract.exe'],
    '7z': [r'C:\Program Files\7-Zip\7z.exe', r'C:\Program Files (x86)\7-Zip\7z.exe'],
}


def bundled_path(name):
    parts = LAYOUT.get(name)
    if not parts:
        return None
    file = BUNDLED_ROOT.joinpath(*parts)
    if file.is_file() and (name != '7z' or file.with_name('7z.dll').is_file()):
        return file
    return None


def lightweight_build():
    """Read a marker embedded by the lightweight PyInstaller build only."""
    if not getattr(sys, 'frozen', False):
        return False
    marker = KAYNAK_KLASORU / 'lightweight-media.json'
    try:
        data = json.loads(marker.read_text(encoding='utf-8'))
        return data == {'schema': 1, 'mode': 'lightweight'}
    except (OSError, ValueError, TypeError):
        return False


def bundled_only():
    if os.environ.get('MEDIASIST_BUNDLED_ONLY') == '1':
        return True
    return bool(getattr(sys, 'frozen', False)) and not lightweight_build()


def _managed_files_valid(group, folder):
    """Verify owned component bytes before trying an externally staged tool."""
    from MedyaBilesenleri import GROUPS
    from MedyaBilesenKurulumu import _MARKER
    marker = folder / _MARKER
    if not marker.is_file() or marker.is_symlink():
        return False
    try:
        data = json.loads(marker.read_text(encoding='utf-8'))
        files = data['files']
        if data.get('schema') != 1 or data.get('managed_by') != 'MediAsist' or data.get('component') != group:
            return False
        if not isinstance(files, dict) or not set(GROUPS[group]['files']).issubset(files):
            return False
        import hashlib
        for name, expected in files.items():
            if not isinstance(name, str) or '/' in name or '\\' in name or name in ('.', '..'):
                return False
            candidate = folder / name
            if candidate.is_symlink() or not candidate.is_file():
                return False
            if hashlib.sha256(candidate.read_bytes()).hexdigest() != expected:
                return False
        return True
    except (OSError, ValueError, TypeError, KeyError):
        return False


def find_group_tools(group):
    """Probe each candidate once and return every executable in one valid group."""
    from MedyaBilesenleri import candidate_directories, component_root
    from MedyaBilesenUyumlulugu import check_compatibility
    if group not in set(GROUP.values()):
        return {}
    owned = component_root().resolve(strict=False) / group
    for folder in candidate_directories(group):
        folder = Path(folder)
        # A MediAsist-owned folder must pass its pinned installed-file hashes.
        if folder.resolve(strict=False) == owned and not _managed_files_valid(group, folder):
            continue
        status = check_compatibility(group, folder)
        if status.get('status') != 'compatible':
            continue
        candidates = {
            name: str(folder / filename)
            for name, (component_group, filename) in LAYOUT.items()
            if component_group == group and (folder / filename).is_file()
        }
        required = {name for name, component_group in GROUP.items()
                    if component_group == group}
        if required.issubset(candidates):
            return candidates
    return {}


def _external_tool(name):
    """Find one compatible *group*, not a randomly matched lone executable."""
    return find_group_tools(GROUP[name]).get(name)


def find_tool(name):
    name = str(name).lower().removesuffix('.exe')
    if name not in LAYOUT:
        return None
    file = bundled_path(name)
    if file:
        return str(file)
    if bundled_only():
        return None
    if lightweight_build():
        return _external_tool(name)
    # Keep the existing source-mode development fallback unchanged.
    choices = [shutil.which(name), *SYSTEM_LOCATIONS.get(name, [])]
    return next((str(file) for file in choices if file and Path(file).is_file()), None)


def origin(name):
    name = str(name).lower().removesuffix('.exe')
    if bundled_path(name):
        return 'Pakete dahil'
    if find_tool(name):
        return 'Harici bileşen' if lightweight_build() else 'Sistemde bulundu'
    return 'Bileşen eksik' if lightweight_build() else 'Paket eksik'
