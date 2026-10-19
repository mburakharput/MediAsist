from Yollar import RAPOR_KLASORU
"""Dizi Adlandirici - salt-okunur kurtarma adayi denetimi.

Mevcut Kurtarma.py dosyasini degistirmez. Yalnizca kalintilari okur;
video/yedek/kalinti dosyalarini tasimaz, silmez veya onarmaz.
"""
import csv
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from tkinter import Tk, filedialog, messagebox

PATTERN = re.compile(
    r"^\.(.+)\.([0-9a-f]{12})\.(backup|temp\.mkv|failed\.mkv)$",
    re.IGNORECASE,
)
FIELDS = [
    "file", "kind", "token", "original", "size", "status",
    "mkv_durumu", "video_izi", "ses_izi", "altyazi_izi", "aciklama",
]


def locate_original(path, match):
    if match.group(3).lower() == "backup":
        return path.with_name(match.group(1))
    return None  # Temp/failed icin kaynak uzanti bilinmiyor.


def find_mkvmerge():
    found = shutil.which("mkvmerge")
    if found:
        return found
    for candidate in (
        Path(r"C:\Program Files\MKVToolNix\mkvmerge.exe"),
        Path(r"C:\Program Files (x86)\MKVToolNix\mkvmerge.exe"),
    ):
        if candidate.is_file():
            return str(candidate)
    return None


def inspect_mkv(path, mkvmerge):
    """Return (state, counts, detail); NO mutation."""
    counts = (0, 0, 0)
    if path.stat().st_size == 0:
        return "GECERSIZ", counts, "Dosya bos (0 bayt)."
    if not mkvmerge:
        return "DOGRULANAMADI", counts, "mkvmerge bulunamadi."
    try:
        result = subprocess.run(
            [mkvmerge, "-J", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            stdin=subprocess.DEVNULL,
        )
        if result.returncode != 0:
            return "GECERSIZ", counts, (
                "mkvmerge kimlik tespiti basarisiz: " + result.stderr.strip()[-220:]
            )
        data = json.loads(result.stdout)
        tracks = data.get("tracks") or []
        counts = tuple(
            sum(t.get("type") == kind for t in tracks)
            for kind in ("video", "audio", "subtitles")
        )
        container = data.get("container") or {}
        if not container.get("recognized", False) or not counts[0]:
            return "GECERSIZ", counts, "Taninmis kapsayici veya video izi yok."
        return "YAPI_OKUNDU", counts, (
            "mkvmerge izleri okudu; medya verisinin tumu test edilmedi."
        )
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return "DOGRULANAMADI", counts, f"Kontrol tamamlanamadi: {exc}"


def scan(folder):
    """Mevcut DiziPanel ile uyumlu kayitlar dondurur."""
    folder = Path(folder)
    mkvmerge = find_mkvmerge()
    findings = []
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        match = PATTERN.fullmatch(path.name)
        if not match:
            continue
        kind = match.group(3).lower()
        original = locate_original(path, match)
        state, counts, detail = inspect_mkv(path, mkvmerge)
        if kind == "backup":
            if original.exists():
                status = "ORIJINAL MEVCUT - ELLE INCELE"
            elif state == "YAPI_OKUNDU":
                status = "ORIJINAL EKSIK - KURTARMA ADAYI (ONAY GEREKLI)"
            else:
                status = "ORIJINAL EKSIK - YEDEK DOGRULANAMADI"
        elif kind == "temp.mkv":
            status = "GECICI CIKTI - ELLE INCELE"
        else:
            status = "BASARISIZ CIKTI - ELLE INCELE"
        findings.append({
            "file": str(path),
            "kind": kind,
            "token": match.group(2),
            "original": str(original) if original else "",
            "size": path.stat().st_size,
            "status": status,
            "mkv_durumu": state,
            "video_izi": counts[0],
            "ses_izi": counts[1],
            "altyazi_izi": counts[2],
            "aciklama": detail,
        })
    return findings


def save_report(folder, findings):
    # Kullanici arsivini degistirme; raporu kodun yanina yaz.
    output_dir = RAPOR_KLASORU
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    report = output_dir / f"Kurtarma_V2_Raporu_{timestamp}.csv"
    with report.open("x", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, delimiter=";")
        writer.writeheader()
        writer.writerows(findings)
    return report


def main():
    root = Tk()
    root.withdraw()
    try:
        chosen = filedialog.askdirectory(title="Kurtarma V2 - incelenecek klasor")
        if not chosen:
            return
        findings = scan(Path(chosen))
        report = save_report(Path(chosen), findings)
        print("\nKURTARMA V2 - SADECE DENETIM")
        print("Bulunan kalinti:", len(findings))
        for item in findings:
            print("\n", item["file"])
            print("  ", item["status"])
            print("  ", item["mkv_durumu"], item["aciklama"])
        print("\nRapor:", report)
        messagebox.showinfo(
            "Kurtarma V2",
            f"Bulunan kalinti: {len(findings)}\n\nRapor:\n{report}\n\n"
            "Video ve yedek dosyalari degistirilmedi.",
        )
    except Exception as exc:
        messagebox.showerror("Kurtarma V2 hatasi", str(exc))
        raise
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
