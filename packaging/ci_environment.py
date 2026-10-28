"""Identify disposable hosted Windows CI without imitating another provider."""
import json
import os
import re


def disposable_provider(environment=None, platform=None):
    env = os.environ if environment is None else environment
    platform = os.name if platform is None else platform
    if platform != 'nt':
        return None
    if env.get('GITHUB_ACTIONS') == 'true' and env.get('RUNNER_ENVIRONMENT') == 'github-hosted':
        return 'github'
    try:
        tags = json.loads(env.get('CI_RUNNER_TAGS', '[]'))
    except (TypeError, ValueError):
        return None
    if (
        env.get('GITLAB_CI') == 'true'
        and env.get('CI_SERVER_HOST') == 'gitlab.com'
        and (
            (env.get('CI_DISPOSABLE_ENVIRONMENT') == 'true' and env.get('CI_SHARED_ENVIRONMENT') != 'true')
            # Verified job 17557364750: official autoscaler creates a fresh VM
            # but exports shared=true and omits the disposable marker.
            or (env.get('CI_RUNNER_ID') == '55554958'
                and env.get('CI_PROJECT_PATH') == 'mediasist-builds/mediasist-windows-probe')
        )
        and isinstance(tags, list)
        and 'saas-windows-medium-amd64' in tags
        and re.fullmatch(r'(?:k8s\.)?saas-windows-medium-amd64\.runners-manager\.gitlab\.com', env.get('CI_RUNNER_DESCRIPTION', ''))
        and re.fullmatch(r'[0-9]+', env.get('CI_JOB_ID', ''))
    ):
        return 'gitlab'
    return None


def require_disposable_windows(environment=None, platform=None):
    provider = disposable_provider(environment, platform)
    if provider is None:
        raise SystemExit('Installer tests require a disposable GitHub-hosted or GitLab.com-hosted Windows runner.')
    return provider


def build_commit(environment=None):
    env = os.environ if environment is None else environment
    value = env.get('CI_COMMIT_SHA', '') if env.get('GITLAB_CI') == 'true' else env.get('GITHUB_SHA', '')
    return value if re.fullmatch(r'[0-9a-fA-F]{40}', value) else 'local-unverified'


if __name__ == '__main__':
    print(json.dumps(dict(provider=require_disposable_windows(), commit=build_commit())))
