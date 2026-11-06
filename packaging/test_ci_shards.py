import importlib.util
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('ci_shards', Path(__file__).with_name('ci_shards.py'))
C = importlib.util.module_from_spec(spec)
spec.loader.exec_module(C)


class ShardEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root/'packaging').mkdir()
        (self.root/'tests').mkdir()
        files = {}
        for index in range(5):
            name = 'tests/test_verify_ci_inputs.py' if index == 4 else f'tests/test_case_{index}.py'
            (self.root/name).write_text('import unittest\nclass Example(unittest.TestCase):\n def test_ok(self): self.assertEqual(2+2,4)\n', encoding='utf8')
            if index != 4:
                files[name] = 'unused-by-planner'
        C.save(self.root/'packaging/github-ci-input-manifest.json', dict(commit='a'*40, tree='b'*40, files=files))

    def evidence(self, plan):
        output = self.root/'results'
        for index, paths in plan['shards'].items():
            C.save(output/f'shard-{index}'/'result.json', dict(plan_id=plan['id'], ci_commit=plan['ci_commit'],
                 index=int(index), passed=True, complete=True, expected=paths,
                 completed=[dict(path=p, sha256=plan['files'][p], passed=True, tests=1, skipped=0) for p in paths]))
        return output

    def test_qt_cleanup_does_not_force_python_garbage_collection(self):
        # Regression for native access violation in stopTest after Qt deletion.
        with patch.object(C.gc, 'collect', side_effect=AssertionError('unsafe forced GC')):
            C.drain_qt_deletes()

    def test_every_reviewed_file_occurs_once_and_plan_is_deterministic(self):
        plan = C.make_plan(self.root)
        self.assertEqual(plan, C.make_plan(self.root))
        combined = [p for group in plan['shards'].values() for p in group]
        self.assertEqual(len(combined), len(set(combined)))
        self.assertEqual(set(combined), set(plan['files']))
        self.assertTrue(all(plan['shards'].values()))

    def test_gate_requires_all_shards_and_exact_commit(self):
        plan = C.make_plan(self.root)
        output = self.evidence(plan)
        self.assertTrue(C.gate(plan, output, self.root)['passed'])
        with self.assertRaises(ValueError):
            C.gate(plan, output, self.root, commit='different-commit')
        with patch.dict(os.environ, CI_PIPELINE_ID='different-pipeline'), self.assertRaises(ValueError):
            C.gate(plan, output, self.root)
        (output/'shard-2/result.json').unlink()
        with self.assertRaises(FileNotFoundError):
            C.gate(plan, output, self.root)

    def test_changed_source_or_tampered_plan_is_rejected(self):
        plan = C.make_plan(self.root)
        output = self.evidence(plan)
        (self.root/'tests/test_case_0.py').write_text('changed', encoding='utf8')
        with self.assertRaises(ValueError):
            C.gate(plan, output, self.root)
        plan['shards']['0'] = []
        with self.assertRaises(ValueError):
            C.check_plan(plan, self.root)

    def test_failed_skipped_partial_and_foreign_results_are_rejected(self):
        plan = C.make_plan(self.root)
        output = self.evidence(plan)
        path = output/'shard-0/result.json'
        original = json.loads(path.read_text('utf8'))
        for update in (dict(passed=False), dict(complete=False), dict(plan_id='foreign'), dict(completed=[])):
            C.save(path, dict(original, **update))
            with self.subTest(update=update), self.assertRaises(ValueError):
                C.gate(plan, output, self.root)
        original['completed'][0]['skipped'] = 1
        C.save(path, original)
        with self.assertRaises(ValueError):
            C.gate(plan, output, self.root)

    def test_real_worker_saves_junit_and_failure_stops_the_group(self):
        plan = C.make_plan(self.root)
        first = plan['shards']['0'][0]
        (self.root/first).write_text('import unittest\nclass Failure(unittest.TestCase):\n def test_bad(self): self.fail("intentional fixture failure")\n', encoding='utf8')
        plan = C.make_plan(self.root)
        output = self.root/'worker-results'
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(C.run_shard(plan, 0, output, self.root, budget=60), 1)
        report = json.loads((output/'result.json').read_text('utf8'))
        self.assertFalse(report['passed'])
        self.assertFalse(report['complete'])
        self.assertEqual(len(report['completed']), 1)
        self.assertTrue(list((output/'cases').glob('*.xml')))

    def test_real_worker_pass_is_complete_and_accepted_by_gate(self):
        plan = C.make_plan(self.root)
        output = self.evidence(plan)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(C.run_shard(plan, 0, output/'shard-0', self.root, budget=60), 0)
        self.assertTrue(C.gate(plan, output, self.root)['passed'])

    def test_timeout_saves_partial_failure_and_junit(self):
        plan = C.make_plan(self.root)
        first = plan['shards']['0'][0]
        (self.root/first).write_text('import time\ntime.sleep(10)\n', encoding='utf8')
        plan = C.make_plan(self.root)
        output = self.root/'timeout-results'
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(C.run_shard(plan, 0, output, self.root, budget=0.05), 1)
        report = json.loads((output/'result.json').read_text('utf8'))
        self.assertFalse(report['passed'])
        self.assertTrue(report['completed'][0]['timeout'])
        self.assertTrue(list((output/'cases').glob('*.execution.xml')))


if __name__ == '__main__':
    unittest.main()
