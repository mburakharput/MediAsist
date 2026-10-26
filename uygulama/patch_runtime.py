"""Signed, in-memory module overlays with atomic activation and crash rollback.

Only the new bootstrap uses this store. It never replaces installed files.
"""
import hashlib
import importlib.abc
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import uuid
from contextlib import contextmanager

from signed_patch import PatchError, verify_patch

# Update trust and bootstrap code must always come from the full installer.
TRUSTED = {'Baslat', 'signed_patch', 'patch_runtime', 'release_updater',
           'update_signature', 'update_config', 'update_ui', 'Yollar'}


def root_for(config):
    return Path(os.environ['LOCALAPPDATA']) / config['asset_prefix'] / 'signed-patches' / config.get('base_version', config['version'])


def base_config(config):
    return dict(config, version=config.get('base_version', config['version']))


class Store:
    def __init__(self, root, config):
        self.root = Path(root)
        self.config = base_config(config)

    @contextmanager
    def locked(self, name="lock"):
        self.root.mkdir(parents=True, exist_ok=True)
        # OS lock is released on crashes; no stale lock recovery races.
        with (self.root / name).open('a+b') as stream:
            stream.seek(0); stream.write(b'0'); stream.flush(); stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                yield
            finally:
                stream.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream, fcntl.LOCK_UN)

    def read(self):
        try:
            state = json.loads((self.root / 'state.json').read_bytes())
        except FileNotFoundError:
            return dict(current=None, previous=None, pending=False, attempt=None)
        if set(state) != {'current', 'previous', 'pending', 'attempt'}:
            raise PatchError('Yama durumu geçersiz.')
        for key in ('current', 'previous'):
            if state[key] is not None and not re.fullmatch('[0-9a-f]{64}', str(state[key])):
                raise PatchError('Yama kimliği geçersiz.')
        return state

    def write(self, state):
        temp = self.root / (uuid.uuid4().hex + '.partial')
        try:
            with temp.open('xb') as stream:
                stream.write(json.dumps(state).encode('ascii'))
                stream.flush(); os.fsync(stream.fileno())
            os.replace(temp, self.root / 'state.json')
        finally:
            temp.unlink(missing_ok=True)

    def validate(self, manifest, signature, archive):
        files = verify_patch(self.config, manifest, signature, archive)
        info = json.loads(manifest)
        if any(Path(p).stem.casefold() in {name.casefold() for name in TRUSTED} for p in files):
            raise PatchError('Güncelleme altyapısı için tam kurulum gerekli.')
        if tuple(map(int, info['version'].split('.'))) <= tuple(map(int, self.config['version'].split('.'))):
            raise PatchError('Yama sürümü temel sürümden yeni olmalı.')
        return info, files

    def bundle(self, identity):
        data = self.root / identity
        def bounded(name, limit):
            with (data / name).open('rb') as stream:
                value = stream.read(limit + 1)
            if len(value) > limit:
                raise PatchError('Yama boyutu geçersiz.')
            return value
        manifest = bounded('manifest.json', 65536)
        signature = bounded('signature', 1024).decode('ascii')
        archive = bounded('archive.zip', 32 * 1024 * 1024)
        if hashlib.sha256(manifest).hexdigest() != identity:
            raise PatchError('Yama kimliği eşleşmiyor.')
        return self.validate(manifest, signature, archive)

    def activate(self, manifest, signature, archive):
        info, _ = self.validate(manifest, signature, archive)
        identity = hashlib.sha256(manifest).hexdigest()
        with self.locked():
            state = self.read()
            if state['pending']:
                raise PatchError('Önce bekleyen yamanın açılışını tamamlayın.')
            current_version = self.bundle(state['current'])[0]['version'] if state['current'] else self.config['version']
            if tuple(map(int, info['version'].split('.'))) <= tuple(map(int, current_version.split('.'))):
                raise PatchError('Eski veya aynı yama yüklenemez.')
            target = self.root / identity
            if not target.exists():
                temp = self.root / (uuid.uuid4().hex + '.staging')
                temp.mkdir()
                try:
                    for name, content in [('manifest.json', manifest), ('signature', signature.encode('ascii')), ('archive.zip', archive)]:
                        with (temp / name).open('xb') as stream:
                            stream.write(content); stream.flush(); os.fsync(stream.fileno())
                    temp.rename(target)
                finally:
                    if temp.exists():
                        import shutil
                        shutil.rmtree(temp)
            self.bundle(identity)
            self.write(dict(current=identity, previous=state['current'], pending=True, attempt=None))
        return info['version']

    def begin(self):
        with self.locked():
            state = self.read()
            if state['pending'] and state['attempt']:
                state = dict(current=state['previous'], previous=None, pending=False, attempt=None)
                self.write(state)
            if not state['current']:
                return None
            try:
                info, files = self.bundle(state['current'])
            except (OSError, ValueError, KeyError, TypeError):
                state = dict(current=state['previous'], previous=None, pending=False, attempt=None)
                self.write(state)
                if not state['current']:
                    return None
                info, files = self.bundle(state['current'])
            token = uuid.uuid4().hex
            if state['pending']:
                state['attempt'] = token
                self.write(state)
            return info, files, token

    def healthy(self, token):
        with self.locked():
            state = self.read()
            if state['pending'] and state['attempt'] == token:
                state.update(pending=False, attempt=None)
                self.write(state)


class Overlay(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def __init__(self, files):
        self.files = {Path(path).stem: content for path, content in files.items()}

    def find_spec(self, fullname, path=None, target=None):
        if fullname in self.files:
            return importlib.util.spec_from_loader(fullname, self)

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        module.__file__ = str(Path(__file__).resolve().parent / (module.__name__ + '.py'))
        exec(compile(self.files[module.__name__], module.__file__, 'exec'), module.__dict__)


_health = None
_lease = None


def bootstrap(config):
    global _health, _lease
    store = Store(root_for(config), config)
    try:
        lease = store.locked("session.lock")
        lease.__enter__()
        _lease = lease
        session = store.begin()
        if session:
            info, files, token = session
            sys.meta_path.insert(0, Overlay(files))
            config['base_version'] = config['version']
            config['version'] = info['version']
            _health = (store, token)
        if not session or not store.read()['pending']:
            _lease.__exit__(None, None, None)
            _lease = None
    except (OSError, ValueError, KeyError, TypeError):
        # Fail closed to the trusted bundled application.
        if _lease:
            _lease.__exit__(None, None, None)
            _lease = None
        return


def mark_healthy():
    global _lease
    if _health:
        store, token = _health
        store.healthy(token)
    if _lease:
        _lease.__exit__(None, None, None)
        _lease = None
