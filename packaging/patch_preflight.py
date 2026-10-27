"""Preflight a signed Python overlay against a known full-installer commit.

Read-only: no package creation, activation, private keys or user data.
Run: python packaging/patch_preflight.py --base-commit <released-sha>
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRUSTED = frozenset({
    "Baslat", "signed_patch", "patch_runtime", "release_updater",
    "update_signature", "update_config", "update_ui", "Yollar",
})

def classify(changed):
    allowed, requires_installer = [], []
    for path in changed:
        if not path.startswith("uygulama/"):
            continue
        filename = path.removeprefix("uygulama/")
        if "/" in filename or not filename.endswith(".py") or filename[:-3] in TRUSTED:
            requires_installer.append(path)
        else:
            allowed.append(path)
    return sorted(allowed), sorted(requires_installer)

def changed_paths(base, head="HEAD"):
    data = subprocess.check_output(
        ["git", "diff", "--name-only", "--diff-filter=ACDMRT", base, head, "--", "uygulama/"],
        cwd=ROOT, text=True, encoding="utf-8",
    )
    return [line.strip() for line in data.splitlines() if line.strip()]

def main(argv=None):
    parser=argparse.ArgumentParser(description="Read-only patch compatibility preflight")
    parser.add_argument("--base-commit", required=True, help="Commit used to build installed full version")
    parser.add_argument("--head", default="HEAD")
    args=parser.parse_args(argv)
    paths=changed_paths(args.base_commit,args.head)
    allowed,blocked=classify(paths)
    report={"patchable_modules":allowed,"requires_full_installer":blocked,
            "full_installer_required":bool(blocked),"changed_application_files":paths}
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 2 if blocked else 0

if __name__=="__main__":
    sys.exit(main())
