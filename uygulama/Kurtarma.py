from Yollar import RAPOR_KLASORU

import csv
import json
import re
from datetime import datetime
from pathlib import Path
from tkinter import Tk, filedialog, messagebox

PATTERN = re.compile(
    r"^\.(.+)\.([0-9a-f]{12})\.(backup|temp\.mkv|failed\.mkv)$",
    re.IGNORECASE
)

def locate_original(path, match):
    name = match.group(1)
    kind = match.group(3).lower()

    if kind == "backup":
        # Yedek adı, orijinal uzantıyı içeriyor.
        return path.with_name(name)

    # Geçici/başarısız çıktı için orijinal uzantı
    # dosya adından kesin belirlenemeyebilir.
    return None

def scan(folder):
    findings = []

    for path in folder.rglob("*"):
        if not path.is_file():
            continue

        match = PATTERN.match(path.name)
        if not match:
            continue

        kind = match.group(3).lower()
        original = locate_original(path, match)

        if kind == "backup":
            status = (
                "ORİJİNAL MEVCUT - ELLE İNCELE"
                if original.exists()
                else "ORİJİNAL EKSİK - KURTARMA ADAYI"
            )
        elif kind == "temp.mkv":
            status = "GEÇİCİ ÇIKTI - ELLE İNCELE"
        else:
            status = "BAŞARISIZ ÇIKTI - ELLE İNCELE"

        findings.append({
            "file": str(path),
            "kind": kind,
            "token": match.group(2),
            "original": str(original) if original else "",
            "size": path.stat().st_size,
            "status": status
        })

    return findings

def save_report(folder, findings):
    # Raporu video arşivinin dışında sakla.
    report_dir = RAPOR_KLASORU
    report_dir.mkdir(exist_ok=True)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report = report_dir / f"Kurtarma_Raporu_{stamp}.csv"

    with report.open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "file", "kind", "token",
                "original", "size", "status"
            ],
            delimiter=";"
        )
        writer.writeheader()
        writer.writerows(findings)

    return report

def main():
    root = Tk()
    root.withdraw()

    folder = filedialog.askdirectory(
        title="Kurtarma için taranacak klasörü seç"
    )
    if not folder:
        root.destroy()
        return

    folder = Path(folder)
    findings = scan(folder)

    print("\nKURTARMA TARAMASI")
    print("=" * 60)
    print("Klasör:", folder)
    print("Bulunan işlem kalıntısı:", len(findings))

    for item in findings:
        print("\nDosya:", item["file"])
        print("Tür:", item["kind"])
        print("Durum:", item["status"])
        print("Boyut:", item["size"], "bayt")

    report = save_report(folder, findings)

    print("\nRapor:", report)
    print("Hiçbir dosya değiştirilmedi.")

    messagebox.showinfo(
        "Tarama tamamlandı",
        f"Bulunan işlem kalıntısı: {len(findings)}\n\n"
        f"Rapor:\n{report}\n\n"
        "Hiçbir video dosyası değiştirilmedi."
    )
    root.destroy()

if __name__ == "__main__":
    main()
