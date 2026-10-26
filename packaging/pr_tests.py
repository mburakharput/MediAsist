"""Run focused PR tests; unknown/shared changes conservatively run all tests."""
import subprocess
import sys

BASE = ["-m", "unittest", "discover", "-s", "tests", "-v"]
MAPPING = {
    "AltyaziOncekiBolumKalibi.py": ["test_recap_pronunciation.py", "test_studio_advanced.py"],
    "AltyaziOncekiBolum.py": ["test_recap_pronunciation.py", "test_studio_advanced.py"],
    "ModernArayuz.py": ["test_studio_advanced.py", "test_embedded_panels.py", "test_modern.py"],
    "update_ui.py": ["test_embedded_panels.py", "test_modern.py"],
    "release_updater.py": ["test_embedded_panels.py"],
}

def main():
    try:
        changed = subprocess.check_output(
            ["git", "diff", "--name-only", "HEAD^1", "HEAD"],
            text=True, stderr=subprocess.DEVNULL,
        ).splitlines()
    except (OSError, subprocess.CalledProcessError):
        changed = []
    selected = set()
    safe = bool(changed)
    for path in changed:
        if path.startswith("tests/test_") and path.endswith(".py"):
            selected.add(path.rsplit("/", 1)[-1])
        elif path.startswith("uygulama/") and path.endswith(".py"):
            files = MAPPING.get(path.rsplit("/", 1)[-1])
            if files is None:
                safe = False
                break
            selected.update(files)
        elif path in (".github/workflows/windows.yml", "packaging/pr_tests.py"):
            selected.add("test_recap_pronunciation.py")
        else:
            safe = False
            break
    if not safe or not selected:
        print("Unknown/shared changes: running entire regression suite.", flush=True)
        return subprocess.call([sys.executable, *BASE])
    print("Changed:", changed, "\\nFocused tests:", sorted(selected), flush=True)
    for filename in sorted(selected):
        code = subprocess.call([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", filename, "-v"])
        if code:
            return code
    return 0

if __name__ == "__main__":
    sys.exit(main())
