"""Plan independent Windows test jobs and require their exact evidence before build."""
import argparse
import faulthandler
import gc
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
COUNT = 4
IMAGE = 'mcr.microsoft.com/windows/server@sha256:7a15615ebaa86fc085707866747b8806d457ab939a97c98c5af50e6c34b4a5d2'
SPLIT_TEST_COUNTS = {
    'tests/test_dual_studio.py': 10,
    'tests/test_integrated.py': 5,
    'tests/test_safety_and_zip.py': 8,
    'tests/test_engines.py': 4,
    'tests/test_linked_video.py': 5,
    'tests/test_studio_advanced.py': 4,
    'tests/test_reference_composition.py': 5,
    'tests/test_studio_workbench.py': 3,
    'tests/test_sub_to_srt.py': 5,
    'tests/test_rar.py': 4,
}
WEIGHTS = {'test_compact_format_menu.py': 362,
           'test_embedded_panels.py': 236, 'test_live_preview.py': 300}
for _stem, _count, _weight in (
    ('dual_studio', 10, 240), ('integrated', 5, 370),
    ('safety_and_zip', 8, 180), ('engines', 4, 190),
    ('linked_video', 5, 230), ('studio_advanced', 4, 320),
    ('reference_composition', 5, 260),
    ('studio_workbench', 3, 260),
    ('sub_to_srt', 5, 260),
    ('rar', 4, 200),
):
    for _index in range(1, _count + 1):
        WEIGHTS[f'test_{_stem}_{_index}.py'] = _weight


def save(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes().replace(b'\r\n', b'\n')).hexdigest()


def plan_id(plan):
    return hashlib.sha256(json.dumps({k: v for k, v in plan.items() if k != 'id'},
                                    sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def make_plan(root=ROOT, commit=None):
    root = Path(root).resolve()
    manifest = json.loads((root/'packaging/github-ci-input-manifest.json').read_text('utf-8-sig'))
    paths = set()
    for name in manifest['files']:
        path = Path(name)
        if len(path.parts) == 2 and path.parts[0] in {'tests', 'update_tests'} and path.name.startswith('test_') and path.suffix == '.py':
            count = SPLIT_TEST_COUNTS.get(path.as_posix())
            if count is not None:
                for index in range(1, count + 1):
                    replacement = path.parent / f'{path.stem}_{index}.py'
                    if not (root / replacement).is_file():
                        raise FileNotFoundError('Missing required split regression: ' + replacement.as_posix())
                    paths.add(replacement.as_posix())
            else:
                paths.add(path.as_posix())
    paths.add('tests/test_verify_ci_inputs.py')
    if len(paths) < COUNT:
        raise ValueError('Insufficient reviewed tests for the shard plan')
    files = {name: digest(root/name) for name in sorted(paths)}
    groups, loads = [[] for _ in range(COUNT)], [0] * COUNT
    for name in sorted(paths, key=lambda p: (-WEIGHTS.get(Path(p).name, 90), p)):
        index = min(range(COUNT), key=lambda i: (loads[i], i))
        groups[index].append(name)
        loads[index] += WEIGHTS.get(Path(name).name, 90)
    plan = dict(schema=1, windows_image=IMAGE, ci_pipeline=os.environ.get('CI_PIPELINE_ID', 'local-unverified'),
                ci_commit=commit if commit is not None else os.environ.get('CI_COMMIT_SHA', 'local-unverified'),
                github_commit=manifest['commit'], github_tree=manifest['tree'], files=files,
                shards={str(i): sorted(group, key=lambda p: (-WEIGHTS.get(Path(p).name, 90), p)) for i, group in enumerate(groups)})
    plan['id'] = plan_id(plan)
    return plan


def check_plan(plan, root=ROOT, commit=None):
    expected = make_plan(root, commit)
    if plan.get('id') != plan_id(plan) or plan != expected:
        raise ValueError('Plan/source/commit mismatch; results from another candidate cannot be reused')


def gate(plan, evidence, root=ROOT, commit=None):
    check_plan(plan, root, commit)
    total = 0
    for index, expected in plan['shards'].items():
        result = json.loads((Path(evidence)/('shard-' + index)/'result.json').read_text('utf-8'))
        if (result.get('plan_id') != plan['id'] or result.get('ci_commit') != plan['ci_commit']
                or result.get('index') != int(index) or result.get('passed') is not True
                or result.get('complete') is not True or result.get('expected') != expected
                or [item['path'] for item in result.get('completed', [])] != expected):
            raise ValueError('Missing, incomplete or stale test evidence for shard ' + index)
        for item in result['completed']:
            if (item.get('sha256') != plan['files'][item['path']] or item.get('passed') is not True
                    or item.get('tests', 0) < 1 or item.get('skipped', 0) != 0):
                raise ValueError('A test file lacks successful evidence: ' + item['path'])
            total += item['tests']
    return dict(passed=True, plan_id=plan['id'], ci_commit=plan['ci_commit'], shards=COUNT, tests=total)


def drain_qt_deletes():
    """Honor deleteLater requested by test cleanup even without app.exec()."""
    core = sys.modules.get('PySide6.QtCore')
    widgets = sys.modules.get('PySide6.QtWidgets')
    if core and widgets and widgets.QApplication.instance():
        core.QCoreApplication.sendPostedEvents(None, core.QEvent.Type.DeferredDelete)
        widgets.QApplication.instance().processEvents()
    # Deliberate: do not force Python GC in a Qt test callback. Python GC can
    # finalize Python wrappers while Qt is processing deferred C++ deletion,
    # causing a native access violation. Each test file runs in its own worker
    # process, so remaining wrappers are released at process exit.


class EvidenceResult(unittest.TextTestResult):
    def __init__(self, *args, report, **kwargs):
        super().__init__(*args, **kwargs)
        self.report = Path(report)
        self.cases = []
        self.current = None
        self.complete = False
        self.persist()

    def persist(self):
        passed = (self.complete and self.testsRun > 0 and self.wasSuccessful()
                  and not self.skipped and not self.expectedFailures)
        save(self.report.with_suffix('.json'), dict(passed=bool(passed), complete=self.complete,
             tests=self.testsRun, skipped=len(self.skipped), failures=len(self.failures),
             errors=len(self.errors), cases=self.cases))
        suite = ET.Element('testsuite', name=self.report.stem, tests=str(self.testsRun),
                           failures=str(len(self.failures)), errors=str(len(self.errors)), skipped=str(len(self.skipped)))
        for case in self.cases:
            classname, _, name = case['id'].rpartition('.')
            node = ET.SubElement(suite, 'testcase', name=name, classname=classname, time=str(case.get('seconds', 0)))
            if case['status'] != 'passed':
                child = ET.SubElement(node, 'skipped' if case['status'] == 'skipped' else 'failure')
                child.text = case.get('message', '')
        self.report.parent.mkdir(parents=True, exist_ok=True)
        target = self.report.with_suffix('.xml')
        temporary = target.with_suffix('.xml.tmp')
        ET.ElementTree(suite).write(temporary, encoding='utf-8', xml_declaration=True)
        temporary.replace(target)

    def startTest(self, test):
        super().startTest(test)
        self.started = time.monotonic()
        self.current = dict(id=test.id(), status='passed')

    def problem(self, test, message, status='failed'):
        if self.current is None:
            self.cases.append(dict(id=test.id(), status=status, message=message))
        else:
            self.current.update(status=status, message=message)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.problem(test, self._exc_info_to_string(err, test))

    def addError(self, test, err):
        super().addError(test, err)
        self.problem(test, self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.problem(test, reason, 'skipped')

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err:
            self.problem(test, self._exc_info_to_string(err, test))

    def stopTest(self, test):
        try:
            drain_qt_deletes()
        except Exception:
            self.errors.append((test, traceback.format_exc()))
            self.problem(test, traceback.format_exc())
        self.current['seconds'] = round(time.monotonic() - self.started, 3)
        self.cases.append(self.current)
        self.current = None
        super().stopTest(test)
        self.persist()


def worker(relative, report, root=ROOT):
    faulthandler.enable()
    faulthandler.dump_traceback_later(180, repeat=True)
    path = Path(relative)
    if len(path.parts) != 2 or path.parts[0] not in {'tests', 'update_tests'} or not path.name.startswith('test_') or path.suffix != '.py':
        raise ValueError('Invalid test file')
    suite = unittest.defaultTestLoader.discover(str(Path(root)/path.parent), pattern=path.name)
    runner = unittest.TextTestRunner(stream=sys.stdout, verbosity=2,
             resultclass=lambda *a, **kw: EvidenceResult(*a, report=report, **kw))
    result = runner.run(suite)
    result.complete = True
    result.persist()
    faulthandler.cancel_dump_traceback_later()
    return 0 if json.loads(Path(report).with_suffix('.json').read_text('utf-8'))['passed'] else 1


def run_shard(plan, index, output, root=ROOT, budget=4800):
    check_plan(plan, root)
    if str(index) not in plan['shards']:
        raise ValueError('Unknown shard')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    result = dict(plan_id=plan['id'], ci_commit=plan['ci_commit'], index=index,
                  expected=plan['shards'][str(index)], completed=[], complete=False, passed=False)
    report = output/'result.json'
    save(report, result)
    deadline = time.monotonic() + budget
    for relative in result['expected']:
        result['active'] = relative
        save(report, result)
        name = relative.replace('/', '__').removesuffix('.py')
        base = output/'cases'/name
        base.parent.mkdir(exist_ok=True)
        log = base.with_suffix('.log')
        began = time.monotonic()
        timed_out = False
        with tempfile.TemporaryDirectory(prefix='ci-profile-', dir=output) as temporary:
            profile = Path(temporary)
            env = dict(os.environ, LOCALAPPDATA=str(profile/'local'), APPDATA=str(profile/'roaming'),
                       USERPROFILE=str(profile/'user'), TEMP=temporary, TMP=temporary,
                       QT_QPA_PLATFORM='offscreen', PYTHONUTF8='1')
            with log.open('w', encoding='utf-8') as stream:
                command = [sys.executable, '-u', str(Path(__file__).resolve()), 'worker',
                           '--file', relative, '--report', str(base.resolve()), '--root', str(Path(root).resolve())]
                process = subprocess.Popen(command, cwd=root, env=env, stdout=stream, stderr=subprocess.STDOUT)
                while process.poll() is None:
                    elapsed = time.monotonic() - began
                    print(f'Shard {index}: {relative}, elapsed {elapsed:.0f}s', flush=True)
                    if elapsed >= 2700 or time.monotonic() >= deadline:
                        process.kill()
                        process.wait(timeout=30)
                        timed_out = True
                        break
                    try:
                        process.wait(timeout=min(30, max(0.1, deadline-time.monotonic())))
                    except subprocess.TimeoutExpired:
                        pass
        data_path = base.with_suffix('.json')
        data = json.loads(data_path.read_text('utf-8')) if data_path.is_file() else {}
        passed = process.returncode == 0 and not timed_out and data.get('passed') is True and data.get('complete') is True
        result['completed'].append(dict(path=relative, sha256=digest(Path(root)/relative),
             passed=passed, tests=data.get('tests', 0), skipped=data.get('skipped', 0),
             seconds=round(time.monotonic()-began, 3), timeout=timed_out, exit_code=process.returncode))
        print(log.read_text('utf-8', errors='replace')[-5000:], flush=True)
        result['active'] = None
        save(report, result)
        if not passed:
            suite = ET.Element('testsuite', name=name + '-execution', tests='1', failures='1')
            case = ET.SubElement(suite, 'testcase', classname='CI.ShardExecution', name=relative)
            ET.SubElement(case, 'failure').text = f'Worker failed or was incomplete: exit={process.returncode}, timeout={timed_out}, skipped={data.get("skipped", 0)}'
            ET.ElementTree(suite).write(base.with_suffix('.execution.xml'), encoding='utf-8', xml_declaration=True)
            return 1
    result.update(complete=True, passed=True)
    save(report, result)
    return 0


def build(plan, evidence, root=ROOT):
    root = Path(root)
    save(root/'ci-results/gate.json', gate(plan, evidence, root))
    deadline = time.monotonic() + 3600
    steps = ['build_windows.py', 'smoke_windows.py', 'upgrade_windows.py', 'patch_acceptance_windows.py']
    state = dict(plan_id=plan['id'], ci_commit=plan['ci_commit'], passed=False, completed=[])
    report = root/'ci-results/build.json'
    save(report, state)
    for step in steps:
        state['active'] = step
        save(report, state)
        try:
            subprocess.run([sys.executable, str(root/'packaging'/step)], cwd=root, check=True,
                           timeout=max(1, deadline-time.monotonic()))
        except (subprocess.SubprocessError, OSError) as error:
            state['error'] = str(error)
            save(report, state)
            return 1
        state['completed'].append(step)
        if step == 'upgrade_windows.py':
            shutil.copytree(root/'release', root/'candidate-release')
        save(report, state)
    state.update(passed=True, active=None)
    save(report, state)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'check', 'run', 'worker', 'gate', 'build', 'qt-cleanup-check'])
    parser.add_argument('--plan', type=Path, default=ROOT/'ci-results/plan.json')
    parser.add_argument('--index', type=int, default=-1)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--evidence', type=Path, default=ROOT/'container-ci-results')
    parser.add_argument('--file')
    parser.add_argument('--report', type=Path)
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    if args.action == 'qt-cleanup-check':
        from ci_environment import require_disposable_windows
        require_disposable_windows()
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QObject
        from shiboken6 import isValid
        app = QApplication.instance() or QApplication([])
        owned = QObject()
        owned.deleteLater()
        drain_qt_deletes()
        if isValid(owned):
            raise RuntimeError('Qt deferred cleanup did not release the test-owned object')
        save(ROOT/'ci-results/qt-cleanup.json', dict(passed=True))
        print('Qt deferred cleanup check passed', flush=True)
        return 0
    if args.action == 'plan':
        plan = make_plan()
        save(args.plan, plan)
        print(json.dumps(dict(plan_id=plan['id'], groups=plan['shards']), indent=2), flush=True)
        return 0
    if args.action == 'worker':
        return worker(args.file, args.report, args.root)
    plan = json.loads(args.plan.read_text('utf-8'))
    check_plan(plan)
    if args.action == 'check':
        if str(args.index) not in plan['shards']:
            raise ValueError('Unknown shard')
        return 0
    if args.action == 'gate':
        evidence = gate(plan, args.evidence)
        save(ROOT/'ci-results/gate.json', evidence)
        print(json.dumps(evidence), flush=True)
        return 0
    from ci_environment import require_disposable_windows
    require_disposable_windows()
    if args.action == 'run':
        return run_shard(plan, args.index, args.output or ROOT/'ci-results'/f'shard-{args.index}')
    return build(plan, args.evidence)


if __name__ == '__main__':
    raise SystemExit(main())
