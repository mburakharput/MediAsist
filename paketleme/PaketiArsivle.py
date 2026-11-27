"""Archive the flat dist layout, excluding private data and generated releases."""
from pathlib import Path
import hashlib
import json
import os
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / 'dist'
BLOCKED = {'token.json', 'credentials.json', 'theme_config.json',
           'archive_workflow.json', 'token_preview.json'}
BLOCKED_SUFFIXES = {'.db', '.sqlite3', '.wal', '.shm'}


def main():
    manifest = json.loads((ROOT / 'paketleme' / 'surum.json').read_text(encoding='utf-8'))
    version = manifest['version']
    if not (BUNDLE / 'MediAsist.exe').is_file() or not (BUNDLE / '_internal').is_dir():
        raise RuntimeError('Önce dist/MediAsist.exe ve dist/_internal içeren paketi derleyin.')
    # Keep release artifacts OUTSIDE dist so the ZIP can never contain itself.
    output = ROOT / 'release'
    output.mkdir(parents=True, exist_ok=True)
    target = output / f'MediAsist-{version}-Bagimsiz-Windows-x64.zip'
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=output, suffix='.zip.tmp',
                                         prefix='.mediasist-', delete=False) as handle:
            temporary = Path(handle.name)
        with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED,
                             compresslevel=6, allowZip64=True) as archive:
            for path in sorted(BUNDLE.rglob('*')):
                if path.is_symlink():
                    raise RuntimeError('Bağlantı dosyası ZIP içine eklenemez: ' + path.name)
                if not path.is_file():
                    continue
                name = path.name
                if (name in BLOCKED or path.suffix.lower() in BLOCKED_SUFFIXES
                        or name.endswith(('-wal', '-shm'))):
                    raise RuntimeError('Kişisel veri adayı derleme çıktısında: ' + name)
                archive.write(path, path.relative_to(BUNDLE).as_posix())
        os.replace(temporary, target)
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    h = hashlib.sha256()
    with target.open('rb') as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            h.update(chunk)
    target.with_suffix('.zip.sha256').write_text(
        h.hexdigest() + '  ' + target.name + '\n', encoding='ascii'
    )
    print(target)
    print('Boyut:', round(target.stat().st_size / (1024 * 1024), 1), 'MB')


if __name__ == '__main__':
    main()
