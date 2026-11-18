"""Restore the pinned CI source overlay, then verify every reviewed input."""
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY_SHA256 = 'c90db2efbd7a51d17d76e7dadbfe720c2c3c37aaf891d31a0c2eb12aaf9f58e0'

def restore(root=ROOT):
    root = Path(root).resolve()
    archive = root / 'packaging/ci-source-overlay.zip'
    if hashlib.sha256(archive.read_bytes()).hexdigest() != OVERLAY_SHA256:
        raise SystemExit('CI source transfer archive hash mismatch')
    with zipfile.ZipFile(archive) as bundle:
        entries = bundle.infolist()
        if len(entries) != 243 or len({i.filename for i in entries}) != 243:
            raise SystemExit('Unexpected or duplicate source transfer entries')
        for item in entries:
            path = (root / item.filename).resolve()
            if not path.is_relative_to(root) or '\\' in item.filename or item.file_size > 5_000_000:
                raise SystemExit('Unsafe source transfer entry')
            if item.filename.split('/')[0] not in {'packaging','paketleme','tasarim','tests','update_tests','uygulama','requirements.txt','requirements-build.txt','release-config.json','build-dependency.json'}:
                raise SystemExit('Unexpected source transfer directory')
        for item in entries:
            path = root / item.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(bundle.read(item))
    return subprocess.call([sys.executable, str(root/'packaging/verify_ci_inputs.py'), '--root', str(root), '--manifest', str(root/'packaging/github-ci-input-manifest.json'), '--report', str(root/'ci-diagnostics/source-inputs.json')])

if __name__ == '__main__':
    from ci_environment import require_disposable_windows
    require_disposable_windows()
    raise SystemExit(restore())
