"""Installer checks reject local and persistent runners before any side effect."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'packaging'))
from ci_environment import build_commit, require_disposable_windows


class DisposableEnvironmentTests(unittest.TestCase):
    def gitlab(self):
        return dict(GITLAB_CI='true', CI_SERVER_HOST='gitlab.com', CI_DISPOSABLE_ENVIRONMENT='true',
                    CI_RUNNER_TAGS='["saas-windows-medium-amd64"]',
                    CI_RUNNER_DESCRIPTION='k8s.saas-windows-medium-amd64.runners-manager.gitlab.com',
                    CI_JOB_ID='17554809502', CI_COMMIT_SHA='a' * 40)

    def test_hosted_windows_providers(self):
        self.assertEqual(require_disposable_windows(self.gitlab(), 'nt'), 'gitlab')
        self.assertEqual(require_disposable_windows(dict(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='github-hosted'), 'nt'), 'github')

    def test_personal_and_persistent_environments_are_rejected(self):
        for env in ({}, dict(CI='true'), dict(GITHUB_ACTIONS='true', RUNNER_ENVIRONMENT='self-hosted')):
            with self.subTest(env=env), self.assertRaises(SystemExit):
                require_disposable_windows(env, 'nt')

    def test_each_gitlab_guard_is_required(self):
        for key in ('GITLAB_CI', 'CI_SERVER_HOST', 'CI_DISPOSABLE_ENVIRONMENT', 'CI_RUNNER_TAGS', 'CI_RUNNER_DESCRIPTION', 'CI_JOB_ID'):
            env = self.gitlab(); env.pop(key)
            with self.subTest(missing=key), self.assertRaises(SystemExit):
                require_disposable_windows(env, 'nt')
        for change in (dict(CI_SHARED_ENVIRONMENT='true'), dict(CI_SERVER_HOST='private.example'),
                       dict(CI_RUNNER_DESCRIPTION='personal-windows'), dict(CI_RUNNER_TAGS='"saas-windows-medium-amd64"'),
                       dict(CI_RUNNER_TAGS='not JSON')):
            with self.subTest(change=change), self.assertRaises(SystemExit):
                require_disposable_windows(dict(self.gitlab(), **change), 'nt')
        with self.assertRaises(SystemExit):
            require_disposable_windows(self.gitlab(), 'posix')

    def test_provenance_uses_the_real_provider_commit(self):
        env = dict(self.gitlab(), GITHUB_SHA='b' * 40)
        self.assertEqual(build_commit(env), 'a' * 40)
        self.assertEqual(build_commit(dict(GITHUB_SHA='b' * 40)), 'b' * 40)
        self.assertEqual(build_commit(dict(CI_COMMIT_SHA='a' * 40)), 'local-unverified')
        self.assertEqual(build_commit(dict(GITHUB_SHA='not-a-commit')), 'local-unverified')

    def test_verified_official_autoscaler_metadata(self):
        env = self.gitlab()
        env.pop('CI_DISPOSABLE_ENVIRONMENT')
        env.update(CI_SHARED_ENVIRONMENT='true', CI_RUNNER_ID='55554958',
                   CI_PROJECT_PATH='mediasist-builds/mediasist-windows-probe')
        self.assertEqual(require_disposable_windows(env, 'nt'), 'gitlab')
        for key in ('CI_RUNNER_ID', 'CI_PROJECT_PATH', 'CI_RUNNER_DESCRIPTION',
                    'CI_RUNNER_TAGS', 'CI_JOB_ID', 'CI_SERVER_HOST', 'GITLAB_CI'):
            invalid = dict(env); invalid.pop(key)
            with self.subTest(missing=key), self.assertRaises(SystemExit):
                require_disposable_windows(invalid, 'nt')
        for change in ({'CI_RUNNER_ID':'123'}, {'CI_PROJECT_PATH':'other/project'}):
            with self.subTest(change=change), self.assertRaises(SystemExit):
                require_disposable_windows(dict(env, **change), 'nt')


if __name__ == '__main__':
    unittest.main()
