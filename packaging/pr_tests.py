"""Run focused PR tests; unknown/shared changes conservatively run all tests."""
import subprocess
import sys

BASE = ["-m", "unittest", "discover", "-s", "tests", "-v"]
MAPPING = {
    'SubMetin.py': ['test_sub_to_srt.py','test_subtitle_quick_format.py','test_studio_advanced.py'],
    'DualStudio.py': ['test_dual_studio.py','test_sub_to_srt.py','test_linked_video.py'],
    'VideoOnizleme.py': ['test_linked_video.py','test_sub_to_srt.py','test_studio_advanced.py'],

    "AltyaziBicimIslemleri.py": ["test_subtitle_position_tools.py", "test_subtitle_quick_format.py", "test_studio_advanced.py"],
    "AltyaziEsleme.py": ["test_pairing_controls.py", "test_subtitle_destination.py", "test_safety_and_zip.py", "test_integrated.py"],
    "AltyaziEslemeEkrani.py": ["test_pairing_controls.py", "test_subtitle_destination.py", "test_embedded_panels.py", "test_media_inputs.py"],
    "IceriAktarmaEkrani.py": ["test_pairing_controls.py", "test_media_inputs.py", "test_safety_and_zip.py", "test_integrated.py"],
    "ModernModuller.py": ["test_archive_controls.py", "test_integrated.py", "test_embedded_panels.py", "test_modern.py", "test_studio_advanced.py", "test_media_inputs.py", "test_integrity_ui.py", "test_missing_sources_ui.py", "test_naming_usability.py"],
    "AltyaziOncekiBolumKalibi.py": ["test_recap_pronunciation.py", "test_studio_advanced.py"],
    "AltyaziOncekiBolum.py": ["test_recap_pronunciation.py", "test_studio_advanced.py"],
    "ModernArayuz.py": ["test_subtitle_position_tools.py", "test_pairing_controls.py", "test_studio_advanced.py", "test_embedded_panels.py", "test_modern.py"],
    "update_ui.py": ["test_embedded_panels.py", "test_modern.py"],
    "release_updater.py": ["test_embedded_panels.py"],
    "CompactFormatMenu.py": ["test_compact_format_menu.py", "test_subtitle_position_tools.py", "test_studio_advanced.py"],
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
