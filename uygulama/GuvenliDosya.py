"""Exclusive publication, durable writes and cooperative cancellation."""
import os
import tempfile
from pathlib import Path

class Cancelled(RuntimeError):
    pass

def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled('İşlem durduruldu; kaynak dosyalar korundu.')

def publish(source, target):
    """Same-volume publication, never overwrite an existing destination."""
    source, target = Path(source), Path(target)
    if os.name == 'nt':
        os.rename(source, target)
    else:
        os.link(source, target)
        source.unlink()
    return target

def atomic_write(path, data):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.'+path.name+'.', suffix='.tmp', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data); handle.flush(); os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)

def exclusive_write(path, data):
    path = Path(path)
    fd, name = tempfile.mkstemp(prefix='.'+path.name+'.', suffix='.tmp', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data); handle.flush(); os.fsync(handle.fileno())
        publish(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return path
