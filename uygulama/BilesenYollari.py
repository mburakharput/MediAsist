"""Resolve private media tools first. Packaged builds never require system tools."""
import os
import shutil
import sys
from pathlib import Path
from Yollar import KAYNAK_KLASORU,ANA_KLASOR

BUNDLED_ROOT = KAYNAK_KLASORU/'araclar' if getattr(sys,'frozen',False) else ANA_KLASOR/'paketleme'/'araclar'
LAYOUT={'ffmpeg':('ffmpeg','ffmpeg.exe'),'ffprobe':('ffmpeg','ffprobe.exe'),
        'mkvmerge':('mkvtoolnix','mkvmerge.exe'),'mkvpropedit':('mkvtoolnix','mkvpropedit.exe'),
        'mkvextract':('mkvtoolnix','mkvextract.exe'),'7z':('7zip','7z.exe')}
SYSTEM_LOCATIONS={'mkvmerge':[r'C:\Program Files\MKVToolNix\mkvmerge.exe',r'C:\Program Files (x86)\MKVToolNix\mkvmerge.exe'],
                  'mkvpropedit':[r'C:\Program Files\MKVToolNix\mkvpropedit.exe',r'C:\Program Files (x86)\MKVToolNix\mkvpropedit.exe'],
                  'mkvextract':[r'C:\Program Files\MKVToolNix\mkvextract.exe',r'C:\Program Files (x86)\MKVToolNix\mkvextract.exe'],
                  '7z':[r'C:\Program Files\7-Zip\7z.exe',r'C:\Program Files (x86)\7-Zip\7z.exe']}


def bundled_path(name):
    parts=LAYOUT.get(name)
    if not parts:return None
    p=BUNDLED_ROOT.joinpath(*parts)
    if p.is_file() and (name!='7z' or p.with_name('7z.dll').is_file()):return p
    return None


def bundled_only():
    return bool(getattr(sys,'frozen',False)) or os.environ.get('MEDIASIST_BUNDLED_ONLY')=='1'


def find_tool(name):
    name=name.lower().removesuffix('.exe')
    p=bundled_path(name)
    if p:return str(p)
    if bundled_only():return None
    choices=[shutil.which(name),*SYSTEM_LOCATIONS.get(name,[])]
    return next((str(p) for p in choices if p and Path(p).is_file()),None)


def origin(name):
    return 'Pakete dahil' if bundled_path(name) else 'Sistemde bulundu' if find_tool(name) else 'Paket eksik'
