"""Read-only Qt DLL diagnostics for disposable Windows CI runners."""
import ctypes
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

def main():
    if sys.platform != "win32" or os.environ.get("GITLAB_CI") != "true":
        raise RuntimeError("Run only on disposable GitLab Windows CI")
    import pefile
    import PySide6
    from PySide6.QtCore import qVersion
    root = Path(PySide6.__file__).parent
    system = Path(os.environ["WINDIR"]) / "System32"
    print(sys.version, platform.platform(), PySide6.__version__, qVersion(), flush=True)
    handle = os.add_dll_directory(str(root))
    seen, report = set(), []
    def inspect(path, chain):
        key = str(path).lower()
        if key in seen:
            return
        seen.add(key)
        if not path.exists():
            report.append({"chain": chain, "missing_file": str(path)})
            return
        with pefile.PE(str(path)) as pe:
            entries = list(getattr(pe, "DIRECTORY_ENTRY_IMPORT", []))
            entries += list(getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", []))
            for entry in entries:
                name = entry.dll.decode("ascii")
                candidates = [path.parent/name, root/name, Path(sys.executable).parent/name, system/name]
                resolved = next((p for p in candidates if p.exists()), None)
                try:
                    ctypes.WinDLL(str(resolved) if resolved else name)
                    status = "loaded"
                except OSError as exc:
                    status = str(exc)
                edge = {"chain": chain + [path.name, name], "resolved": str(resolved) if resolved else None, "load": status}
                report.append(edge)
                print(edge, flush=True)
                if resolved and resolved.parent != system:
                    inspect(resolved, chain + [path.name])
    for path in [root/"QtMultimedia.pyd", root/"Qt6Multimedia.dll", *sorted((root/"plugins"/"multimedia").glob("*.dll"))]:
        inspect(path, [])
    output = Path("ci-diagnostics")
    output.mkdir(exist_ok=True)
    (output/"dll-report.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    # Fresh process avoids masking import failures with the diagnostic preloads.
    result = subprocess.run([sys.executable, "-c", "from PySide6.QtCore import QCoreApplication; from PySide6.QtMultimedia import QMediaPlayer, QMediaFormat; app=QCoreApplication([]); fmt=QMediaFormat(); codecs=fmt.supportedVideoCodecs(QMediaFormat.ConversionMode.Decode); print('Qt video decode codecs:', codecs, flush=True); raise SystemExit(0 if codecs else 'No usable Qt video backend')"])
    handle.close()
    return result.returncode

if __name__ == "__main__":
    sys.exit(main())
