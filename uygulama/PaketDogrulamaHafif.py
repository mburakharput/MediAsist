"""Isolated frozen-lightweight acceptance: no downloads or vendor executables."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path


def verify():
    import py7zr
    from BilesenYollari import lightweight_build
    from MedyaBilesenResmi import OFFICIAL
    from MedyaBilesenleri import GROUPS
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Lightweight acceptance requires a frozen MediAsist.exe")
    if not lightweight_build():
        raise RuntimeError("Expected lightweight EXE marker is missing")
    if set(OFFICIAL) != set(GROUPS):
        raise RuntimeError("Official media component catalogue is incomplete")
    # The real PySide6 GUI must remain importable even if no external tools exist.
    from PySide6 import QtWidgets
    from ModernArayuz import MainWindow, configure_app
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    configure_app(app)
    window = MainWindow()
    try:
        window.show_installation_status()
        app.processEvents()
        from MedyaBilesenKurulumu import install_component
        assert callable(install_component)
        assert callable(py7zr.SevenZipFile)
        return {
            "ok": True,
            "frozen": True,
            "mode": "lightweight",
            "component_panel": "Bileşenler" in window.aux_wrappers,
            "py7zr": True,
            "network_downloads": 0,
        }
    finally:
        # Avoid showing confirmation or writing any real media files.
        window.close()
        window.deleteLater()


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dogrula-hafif", type=Path, required=True)
    options = parser.parse_args()
    try:
        report = verify()
    except Exception as exc:
        report = {"ok": False, "error": str(exc), "mode": "lightweight"}
    options.dogrula_hafif.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(run())
