#!/usr/bin/env python3
"""MediAsist tam regresyon: bagimsiz gruplar, canli izleme, ayrintili sureler."""
import argparse
import datetime as dt
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent
TESTS = ROOT / 'tests'
SLOW_SPLITS = {'test_inline_utilities.py': ['test_inline_utilities_part1.py', 'test_inline_utilities_part2.py'], 'test_integrated_2.py': ['test_integrated_2_part1.py', 'test_integrated_2_part2.py'], 'test_integrated_3.py': ['test_integrated_3_part1.py', 'test_integrated_3_part2.py'], 'test_integrated_4.py': ['test_integrated_4_part1.py', 'test_integrated_4_part2.py'], 'test_linked_video_3.py': ['test_linked_video_3_part1.py', 'test_linked_video_3_part2.py'], 'test_rar_4.py': ['test_rar_4_part1.py', 'test_rar_4_part2.py'], 'test_safety_and_zip_7.py': ['test_safety_and_zip_7_part1.py', 'test_safety_and_zip_7_part2.py'], 'test_studio_advanced_3.py': ['test_studio_advanced_3_part1.py', 'test_studio_advanced_3_part2.py'], 'test_studio_advanced_4.py': ['test_studio_advanced_4_part1.py', 'test_studio_advanced_4_part2.py'], 'test_translation_connection.py': ['test_translation_connection_part1.py', 'test_translation_connection_part2.py', 'test_translation_connection_part3.py']}

GROUPED = ('test_reference_composition', 'test_studio_workbench', 'test_sub_to_srt', 'test_dual_studio', 'test_ass_preview', 'test_compact_format_menu', 'test_embedded_panels', 'test_inplace_archive', 'test_media_export', 'test_media_inputs', 'test_mkv_tracks', 'test_naming_usability', 'test_pairing_controls', 'test_regressions', 'test_subtitle_destination', 'test_subtitle_position_tools', 'test_symbols_and_colors')


def test_files():
    all_files = sorted(TESTS.glob('test_*.py'))
    return [path for path in all_files if not (
        (path.stem in GROUPED and list(TESTS.glob(path.stem + '_[0-9]*.py')))
        or (path.name in SLOW_SPLITS and all((TESTS / name).is_file() for name in SLOW_SPLITS[path.name]))
    )]


def verdict(code, output):
    ran = re.search(r'(?m)^Ran\s+(\d+)\s+tests?\s+in\s+', output)
    count = int(ran.group(1)) if ran else None
    summary_ok = bool(re.search(r'(?m)^OK(?:\s*\(.*\))?\s*$', output))
    if code == 0 and summary_ok and count and count > 0:
        return 'GECTI', count
    if code == 0 and count == 0:
        return 'TEST_BULUNAMADI', 0
    if code == 0 and not summary_ok:
        return 'RAPOR_BELIRSIZ', count
    if summary_ok:
        return f'SUREC_HATASI (kod {code}, testler OK)', count
    return f'HATA (kod {code})', count


def last_running_test(stderr_path):
    try:
        # Avoid reading the complete log while Python/Qt is still running.
        with stderr_path.open('rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 8192))
            lines = f.read().decode('utf-8', 'replace').splitlines()
        for line in reversed(lines):
            match = re.search(r'(test_[\w]+\s+\([^\n]+\))\s*\.\.\.', line)
            if match:
                return match.group(1)
    except OSError:
        pass
    return 'henüz belirlenemedi'


def terminate_tree(proc):
    if proc.poll() is not None:
        return
    if os.name == 'nt':
        # Killing the whole process tree avoids orphaned Qt/ffmpeg helpers.
        try:
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=10, check=False)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()
    else:
        proc.kill()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def run_file(path, suite, outdir, timeout, heartbeat):
    name = path.name
    label = f'{suite.name}/{name}'
    safe_label = label.replace('/', '__')
    out_path = outdir / (safe_label + '.stdout.log')
    err_path = outdir / (safe_label + '.stderr.log')
    env = os.environ.copy()
    temp_root = outdir / 'tmp'
    temp_root.mkdir(parents=True, exist_ok=True)
    env.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8',
               PYTHONDONTWRITEBYTECODE='1',
               TEMP=str(temp_root), TMP=str(temp_root), TMPDIR=str(temp_root))
    env.setdefault('QT_QPA_PLATFORM', 'offscreen')
    cmd = [sys.executable, '-u', '-m', 'unittest', 'discover',
           '-s', str(suite), '-p', name, '-v', '--durations', '0']
    start = time.monotonic()
    code = None
    timed_out = False
    try:
        with out_path.open('wb') as stdout, err_path.open('wb') as stderr:
            proc = subprocess.Popen(cmd, cwd=ROOT, env=env,
                                    stdout=stdout, stderr=stderr)
            next_update = start + heartbeat
            try:
                while proc.poll() is None:
                    elapsed = time.monotonic() - start
                    if elapsed >= timeout:
                        timed_out = True
                        print(f'  ZAMAN ASIMI | son test: {last_running_test(err_path)}', flush=True)
                        terminate_tree(proc)
                        break
                    if time.monotonic() >= next_update:
                        print(f'  Calisiyor: {elapsed:.0f} sn | son test: {last_running_test(err_path)}', flush=True)
                        next_update = time.monotonic() + heartbeat
                    time.sleep(0.25)
            finally:
                if proc.poll() is None:
                    terminate_tree(proc)
            code = proc.returncode
        output = out_path.read_text(encoding='utf-8', errors='replace') + '\n' + err_path.read_text(encoding='utf-8', errors='replace')
        status, n = ('ZAMAN_ASIMI', None) if timed_out else verdict(code, output)
    except Exception as exc:
        status, n = 'BASLATMA_HATASI', None
        err_path.write_text(f'{type(exc).__name__}: {exc}', encoding='utf-8')
    elapsed = time.monotonic() - start
    return status, n, elapsed, code, last_running_test(err_path)


def slowest_tests(stderr_path):
    """Parse Python unittest --durations, preserving measured (not guessed) data."""
    if not stderr_path.exists():
        return []
    text = stderr_path.read_text(encoding='utf-8', errors='replace')
    found = []
    # Python 3.12+ prints '1.234s test_name (...)'.
    for line in text.splitlines():
        match = re.match(r'^\s*([0-9]+(?:\.[0-9]+)?)s\s+(.+test_[^\r\n]+)$', line)
        if match:
            found.append((float(match.group(1)), match.group(2)))
    return sorted(found, reverse=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--timeout', type=int, default=180)
    parser.add_argument('--heartbeat', type=int, default=15)
    args = parser.parse_args()
    if args.timeout < 5 or args.heartbeat < 1:
        parser.error('Timeout >= 5 ve heartbeat >= 1 olmali')
    if not TESTS.is_dir():
        print('HATA: tests klasoru bulunamadi:', TESTS)
        return 2
    jobs = [(TESTS, path) for path in test_files()]
    update_tests = ROOT / 'update_tests'
    if update_tests.is_dir():
        jobs.extend((update_tests, path) for path in sorted(update_tests.glob('test_*.py')))
    if not jobs:
        print('HATA: Test dosyasi bulunamadi')
        return 2
    now = dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    outdir = ROOT / 'test-sonuclari' / ('regresyon-' + now)
    outdir.mkdir(parents=True, exist_ok=True)
    totals = {'GECTI': 0, 'HATA': 0, 'ZAMAN_ASIMI': 0,
              'SUREC_HATASI': 0, 'DIGER': 0}
    records = []
    duration_records = []
    for idx, (suite, path) in enumerate(jobs, 1):
        label = f'{suite.name}/{path.name}'
        print(f'[{idx}/{len(jobs)}] %{idx * 100 // len(jobs)} {label}', flush=True)
        status, count, elapsed, code, last = run_file(path, suite, outdir, args.timeout, args.heartbeat)
        category = status.split(' (', 1)[0]
        totals[category if category in totals else 'DIGER'] += 1
        line = (f'{status} : {label} | test={count if count is not None else "?"} '
                f'| sure={elapsed:.1f}sn | kod={code if code is not None else "?"} '
                f'| son_test={last}')
        records.append(line)
        for secs, test_name in slowest_tests(outdir / (label.replace('/', '__') + '.stderr.log')):
            duration_records.append((secs, label, test_name))
        print('  ' + line, flush=True)
    summary = [f'MediAsist regresyon | {dt.datetime.now().isoformat(timespec="seconds")} '
               f'| Grup siniri: {args.timeout} sn | Grup: {len(jobs)}',
               *records, '', ' | '.join(f'{k}: {v}' for k, v in totals.items()),
               'Rapor klasoru: ' + str(outdir)]
    (outdir / 'en-yavas-testler.txt').write_text(
        'Tekil test sureleri (Python unittest --durations 0):\n' +
        ''.join(f'{seconds:.3f} sn | {filename} | {test_name}\n'
                for seconds, filename, test_name in sorted(duration_records, reverse=True)),
        encoding='utf-8-sig')
    (outdir / 'ozet.txt').write_text('\n'.join(summary) + '\n', encoding='utf-8-sig')
    print('\n' + summary[-2] + '\nRapor: ' + str(outdir / 'ozet.txt'), flush=True)
    return 0 if totals['GECTI'] == len(jobs) else 1


if __name__ == '__main__':
    sys.exit(main())
