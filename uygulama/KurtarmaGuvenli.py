"""Kurtarma V3: never overwrite a target, never mutate backup."""
import hashlib
import os
import shutil
import uuid
from pathlib import Path

from KurtarmaV2 import PATTERN, locate_original, inspect_mkv, find_mkvmerge


def sha256(path,cancel=None):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b''):
            from GuvenliDosya import check_cancel
            check_cancel(cancel)
            digest.update(chunk)
    return digest.hexdigest()


def preview(backup,cancel=None):
    backup = Path(backup).resolve()
    match = PATTERN.fullmatch(backup.name)
    if match is None or match.group(3).lower() != 'backup':
        raise ValueError('Sadece taninan .backup dosyalari geri yuklenebilir.')
    if not backup.is_file():
        raise FileNotFoundError('Yedek bulunamadi.')
    destination = locate_original(backup, match)
    if destination is None or destination.parent != backup.parent:
        raise ValueError('Hedef yolu dogrulanamadi.')
    if destination.exists() or destination.is_symlink():
        raise FileExistsError('Orijinal/hedef zaten mevcut; uzerine yazma yasak.')
    state, counts, detail = inspect_mkv(backup, find_mkvmerge())
    if state != 'YAPI_OKUNDU':
        raise ValueError('Yedek yapisi dogrulanamadi: ' + state + ' - ' + detail)
    info = backup.stat()
    return {'backup': backup, 'destination': destination, 'size': info.st_size,
            'mtime_ns': info.st_mtime_ns, 'tracks': counts,
            'sha256': sha256(backup,cancel), 'detail': detail}


def restore(plan,cancel=None):
    """Copy to private temp; verify; publish via hardlink without overwrite.

    Backup is preserved. If another file appears at destination, fail closed.
    """
    backup = Path(plan['backup'])
    target = Path(plan['destination'])
    if not backup.is_file() or backup.stat().st_size != plan['size'] or backup.stat().st_mtime_ns != plan['mtime_ns']:
        raise RuntimeError('Yedek onizlemeden sonra degismis; islemi tekrarlayin.')
    if target.exists() or target.is_symlink():
        raise FileExistsError('Hedef zaten mevcut; uzerine yazilmayacak.')
    if sha256(backup,cancel) != plan['sha256']:
        raise RuntimeError('Yedek SHA-256 ozeti degismis.')
    # Absent-target policy: create an exclusive temp, then publish a hardlink.
    # os.link() fails if target exists, including a concurrent creation.
    temporary = target.parent / ('.' + target.name + '.' + uuid.uuid4().hex + '.restoretmp')
    published = False
    try:
        with backup.open('rb') as reader, temporary.open('xb') as writer:
            from GuvenliDosya import check_cancel
            for chunk in iter(lambda:reader.read(4*1024*1024),b''):
                check_cancel(cancel);writer.write(chunk)
            writer.flush()
            os.fsync(writer.fileno())
        if sha256(temporary,cancel) != plan['sha256']:
            raise RuntimeError('Geri yukleme kopyasi SHA-256 uyusmuyor.')
        # Recheck original to catch modifications during the long copy.
        if sha256(backup,cancel) != plan['sha256']:
            raise RuntimeError('Yedek kopyalama esnasinda degismis.')
        from GuvenliDosya import check_cancel
        check_cancel(cancel)
        try:os.link(temporary, target)
        except OSError:
            if os.name!='nt':raise
            os.rename(temporary,target)
        published = True
        if sha256(target) != plan['sha256']:
            raise RuntimeError('Hedef SHA-256 uyusmuyor; elle kontrol edin.')
        return target
    finally:
        # Never automatically delete a published target; keep it for inspection.
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass
