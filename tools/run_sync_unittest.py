"""Stream unittest output without PowerShell 5.1 stderr-as-error conversion."""
from __future__ import annotations
import os
from pathlib import Path
import subprocess
import sys

def main() -> int:
    if len(sys.argv) != 4:
        print("Usage: run_sync_unittest.py PYTHON PROJECT_ROOT REPORT", file=sys.stderr)
        return 2
    python, root, report = sys.argv[1:]
    argv = [python, "-u", "-m", "unittest", "discover", "-s", "tests",
            "-p", "test_auto_sync.py", "-v"]
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    with Path(report).open("w", encoding="utf-8", errors="replace") as log:
        with subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace",
                              bufsize=1) as process:
            assert process.stdout is not None
            for line in process.stdout:
                print(line, end="", flush=True)
                log.write(line)
                log.flush()
            return process.wait()

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
