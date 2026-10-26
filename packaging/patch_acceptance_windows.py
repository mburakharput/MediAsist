"""Build and exercise a TEST ONLY installer on disposable GitHub Windows runners.

No production signing key is read. The test signing key exists only in this
process's memory. Network update responses are synthetic signed fixtures.
"""
from pathlib import Path
import ctypes
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'uygulama'))


def require_disposable_runner():
    if os.name != 'nt' or os.environ.get('GITHUB_ACTIONS') != 'true' or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted':
        raise SystemExit('Acceptance installer tests require a disposable GitHub-hosted Windows runner.')
    if not ctypes.windll.shell32.IsUserAnAdmin():
        raise SystemExit('The disposable runner must support installer tests.')


def package(config, key, version, code):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr('uygulama/ModernArayuz.py', code)
    archive = buffer.getvalue()
    manifest = json.dumps(dict(schema=1, app=config['asset_prefix'], base_version=config['version'],
                               version=version, archive_sha256=hashlib.sha256(archive).hexdigest(),
                               files={'uygulama/ModernArayuz.py': hashlib.sha256(code).hexdigest()}), sort_keys=True).encode('ascii')
    return manifest, key.sign(manifest).signature.hex(), archive


def fixture_release(directory, config, version, bundle):
    manifest, signature, archive = bundle
    stem = config['asset_prefix']+'-'+version+'-patch'
    tag = config['tag_prefix']+version
    prefix = 'https://github.com/'+config['repository']+'/releases/download/'+tag+'/'
    assets, responses = [], {}
    for suffix, content in [('.zip', archive), ('-manifest.json', manifest), ('-manifest.json.sig', signature.encode('ascii'))]:
        path = directory / (stem+suffix)
        path.write_bytes(content)
        url = prefix+path.name
        assets.append(dict(name=path.name, state='uploaded', browser_download_url=url))
        responses[url] = str(path)
    return dict(tag_name=tag, draft=False, prerelease=False, assets=assets), responses


def wait_report(path, expected='passed', timeout=55):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        if path.is_file():
            data = json.loads(path.read_text('utf-8'))
            if data['status'] == 'failed':
                raise RuntimeError('Acceptance UI failed: '+json.dumps(data))
            if data['status'] == expected:
                if not data['frozen']:
                    raise RuntimeError('Acceptance must exercise the frozen EXE')
                return data
        time.sleep(.1)
    raise RuntimeError('Timed out waiting for frozen acceptance report: '+path.name)


def wait_pid(pid):
    # Only a PID reported by our signed fixture is used; never enumerate/kill apps.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if handle:
        try:
            if kernel.WaitForSingleObject(handle, 15000) != 0:
                raise RuntimeError('Our frozen fixture process did not exit')
        finally:
            kernel.CloseHandle(handle)


def main():
    require_disposable_runner()
    from nacl.signing import SigningKey
    from patch_runtime import Store
    from signed_patch import PatchError
    config_path = ROOT / 'release-config.json'
    original_config = config_path.read_bytes()
    original_update_config = (ROOT/'uygulama/update_config.py').read_bytes()
    original_build_manifest = (ROOT/'paketleme/surum.json').read_bytes()
    config = json.loads(original_config)
    key = SigningKey.generate()  # Never serialize the private key.
    config['signing_public_key'] = key.verify_key.encode().hex()
    artifacts = ROOT/'acceptance-artifacts'
    artifacts.mkdir(exist_ok=True)
    report = dict(test_only=True, production_key_used=False, commit=os.environ['GITHUB_SHA'],
                  installer_version=config['version'], checks={})
    target = Path(os.environ['ProgramW6432'])/('MediAsist-PatchAcceptance-'+uuid.uuid4().hex)
    if target.exists():
        raise RuntimeError('Disposable installation target already exists')
    owned = []
    installed = False
    try:
        config_path.write_text(json.dumps(config), encoding='utf-8')
        subprocess.run([sys.executable, str(ROOT/'packaging/build_windows.py')], cwd=ROOT, check=True)
        built = ROOT/'release'/f"MediAsist-{config['version']}-Setup-x64.exe"
        test_installer = artifacts/'MediAsist-TEST-ONLY-Setup-x64.exe'
        built.replace(test_installer)
        report['installer_sha256'] = hashlib.sha256(test_installer.read_bytes()).hexdigest()
        (artifacts/(test_installer.name+'.sha256')).write_text(report['installer_sha256']+'  '+test_installer.name+'\n', encoding='ascii')
        with tempfile.TemporaryDirectory(prefix='mediassist-patch-acceptance-') as directory:
            scratch = Path(directory)
            env = dict(os.environ, LOCALAPPDATA=str(scratch/'profile'), APPDATA=str(scratch/'roaming'),
                       USERPROFILE=str(scratch/'user'), QT_QPA_PLATFORM='offscreen', PYTHONUTF8='1')
            for name in ['profile', 'roaming', 'user']:
                (scratch/name).mkdir()
            fixture_input = scratch/'input.json'
            fixture_report = scratch/'result.json'
            env.update(MEDIASIST_ACCEPTANCE_INPUT=str(fixture_input), MEDIASIST_ACCEPTANCE_REPORT=str(fixture_report))
            exe = target/'MediAsist.exe'
            def install():
                subprocess.run([str(test_installer), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART',
                                '/NOCLOSEAPPLICATIONS', '/DIR='+str(target), '/LOG='+str(scratch/'install.log')], check=True, timeout=300)
            install(); installed = True
            if not exe.is_file() or not list(target.glob('unins*.exe')):
                raise RuntimeError('Test installer did not produce an installed EXE')
            install_hash = hashlib.sha256(exe.read_bytes()).hexdigest()
            marker = scratch/'profile/MediAsist/synthetic-user-data.txt'
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_bytes(b'synthetic preserved user data')
            baseline = scratch/'baseline.json'
            subprocess.run([str(exe), '--dogrula', str(baseline), '--yalniz-dahili'], env=env, cwd=scratch,
                           timeout=120, check=True, capture_output=True)
            if json.loads(baseline.read_text('utf-8')).get('ok') is not True:
                raise RuntimeError('Original frozen application self-check failed')
            report['checks']['installed_baseline_startup'] = True
            store = Store(scratch/'profile/MediAsist/signed-patches'/config['version'], config)
            fixture_code = (ROOT/'packaging/fixtures/patch_acceptance_ui.py').read_bytes()
            def v(number):
                return '.'.join(config['version'].split('.')[:3]+[str(1000+number)])
            def launch(mode, **extra):
                fixture_report.unlink(missing_ok=True)
                fixture_input.write_text(json.dumps(dict(mode=mode, **extra)), encoding='utf-8')
                proc = subprocess.Popen([str(exe)], env=env, cwd=scratch, creationflags=subprocess.CREATE_NO_WINDOW)
                owned.append(proc)
                return proc
            def observe(expected):
                process = launch('observe')
                data = wait_report(fixture_report)
                process.wait(timeout=15)
                if data['version'] != expected or data['pending']:
                    raise RuntimeError('Incorrect effective version or missing health acknowledgement')
                return data
            first = package(config, key, v(1), fixture_code)
            store.activate(*first)
            observe(v(1))
            report['checks']['frozen_signed_overlay_and_health'] = True
            second = package(config, key, v(2), fixture_code)
            release, responses = fixture_release(scratch, config, v(2), second)
            before = (store.root/'state.json').read_bytes()
            proc = launch('cancel', target_version=v(2), release=release, responses=responses)
            data = wait_report(fixture_report); proc.wait(timeout=15)
            if not data.get('cancelled_close') or (store.root/'state.json').read_bytes() != before:
                raise RuntimeError('Cancelled window close activated a patch')
            report['checks']['cancelled_in_app_update_does_not_activate'] = True
            proc = launch('handoff', target_version=v(2), release=release, responses=responses)
            data = wait_report(fixture_report); proc.wait(timeout=15); wait_pid(data['pid'])
            if data['version'] != v(2) or data['pending'] or len(data['requests']) != 0:
                # Restarted child is already at target; it must not check/download again.
                raise RuntimeError('In-app update did not relaunch the verified target')
            report['checks']['real_in_app_check_download_activate_restart'] = True
            state = store.read()
            if store.bundle(state['current'])[0]['version'] != v(2):
                raise RuntimeError('Activated pointer has the wrong version')
            bad = package(config, key, v(3), b'raise SystemExit(77)\n')
            store.activate(*bad)
            proc = launch('observe'); proc.wait(timeout=30)
            if proc.returncode != 77 or not store.read()['pending'] or not store.read()['attempt']:
                raise RuntimeError('Signed startup failure did not leave an unconfirmed trial')
            observe(v(2))
            report['checks']['failed_startup_rolls_back_previous_patch'] = True
            store.activate(*package(config, key, v(4), fixture_code))
            proc = launch('hold'); wait_report(fixture_report, expected='started')
            attempt = store.read()['attempt']
            concurrent_report = scratch/'concurrent.json'
            subprocess.run([str(exe), '--dogrula', str(concurrent_report), '--yalniz-dahili'], env=env, cwd=scratch,
                           timeout=120, check=True, capture_output=True)
            if store.read()['attempt'] != attempt or store.bundle(store.read()['current'])[0]['version'] != v(4):
                raise RuntimeError('Concurrent launch rolled back an active trial')
            proc.kill(); proc.wait(timeout=15)
            observe(v(2))
            report['checks']['concurrent_launch_and_forced_exit_rollback'] = True
            tampered = package(config, key, v(5), fixture_code)
            try:
                store.activate(tampered[0], '00'*64, tampered[2])
            except PatchError:
                pass
            else:
                raise RuntimeError('Bad signature was accepted')
            report['checks']['invalid_signature_rejected'] = True
            # Reinstall only our isolated test target, retaining synthetic profile data.
            install()
            if marker.read_bytes() != b'synthetic preserved user data' or hashlib.sha256(exe.read_bytes()).hexdigest() != install_hash:
                raise RuntimeError('Installation or synthetic profile changed unexpectedly')
            observe(v(2))
            report['checks']['reinstall_preserves_synthetic_data_and_overlay'] = True
            for process in owned:
                if process.poll() is None:
                    process.kill(); process.wait(timeout=15)
            uninstall = next(target.glob('unins*.exe'))
            subprocess.run([str(uninstall), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'], check=True, timeout=180)
            installed = False
            if marker.read_bytes() != b'synthetic preserved user data':
                raise RuntimeError('Uninstall changed synthetic profile data')
            report['checks']['test_uninstall_preserves_synthetic_data'] = True
        report['ok'] = True
    finally:
        for process in owned:
            if process.poll() is None:
                process.kill(); process.wait(timeout=15)
        if installed:
            uninstallers = list(target.glob('unins*.exe'))
            if uninstallers:
                subprocess.run([str(uninstallers[0]), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART'], timeout=180)
        config_path.write_bytes(original_config)
        (ROOT/'uygulama/update_config.py').write_bytes(original_update_config)
        (ROOT/'paketleme/surum.json').write_bytes(original_build_manifest)
        (artifacts/'patch-acceptance.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
        (artifacts/'README.txt').write_text('TEST ONLY. Built with an ephemeral public test key. Not a production release. Never install over a real MediAsist installation.\n', encoding='ascii')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
