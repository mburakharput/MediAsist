"""Disposable CI-only acceptance of all three real official portable archives.

Uses actual vendor bytes, pinned archive/member hashes, executable version probes,
and a temporary component root. No Setup, registration, PATH or user data changes.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uygulama"))


def main():
    from ci_environment import require_disposable_windows, build_commit
    require_disposable_windows()
    from MedyaBilesenResmi import OFFICIAL, install_official
    from MedyaBilesenleri import GROUPS
    from MedyaBilesenUyumlulugu import check_compatibility

    report = {"source": "official pinned downloads", "commit": build_commit(), "components": {}}
    with tempfile.TemporaryDirectory(prefix="mediasist-official-components-") as tmp:
        root = Path(tmp) / "components"
        for group in GROUPS:
            print("Downloading and verifying official component:", group, flush=True)
            result = install_official(group, root=root, approved=True)
            installed = root / group
            status = check_compatibility(group, installed)
            if (result.get("status") != "installed" or
                    status.get("status") != "compatible" or
                    any(not (installed / name).is_file() for name in GROUPS[group]["files"])):
                raise RuntimeError("Real vendor component is unusable: " + group)
            if any(path.name.startswith(".mediasist-official-") or
                   path.name.startswith(".mediasist-stage-")
                   for path in root.iterdir()):
                raise RuntimeError("Disposable archive files remained: " + group)
            report["components"][group] = {
                "status": "compatible",
                "version": status.get("version"),
                "archive_sha256": OFFICIAL[group]["sha256"],
                "temporary_archives_removed": True,
            }
    output = ROOT / "ci-diagnostics"
    output.mkdir(exist_ok=True)
    (output / "official-component-check.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print("All three official portable media tools verified in isolation.", flush=True)


if __name__ == "__main__":
    main()
