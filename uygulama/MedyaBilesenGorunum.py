"""Prepare read-only, human-readable external media component diagnostics.

These findings are advisory: the packaged runtime still uses bundled media
tools. No executable path is promoted to a trusted runtime dependency here.
"""
from MedyaBilesenleri import GROUPS, candidate_directories
from MedyaBilesenUyumlulugu import check_compatibility

LABELS = {
    "ffmpeg": "FFmpeg / FFprobe",
    "mkvtoolnix": "MKVToolNix",
    "7zip": "7-Zip",
}
DETAILS = {
    "compatible": "Araç grubu çalışıyor; sürüm tutarlı.",
    "missing": "Gerekli program veya DLL dosyaları eksik.",
    "too_old": "Bulunan araç sürümü asgari gereksinimi karşılamıyor.",
    "version_mismatch": "Aynı gruptaki araçların sürümleri uyuşmuyor.",
    "probe_failed": "Araç sürümü okunamadı veya başlatılamadı.",
}


def scan_external_components(*, candidate_provider=None, compatibility_checker=None):
    """Return diagnostic rows; never change the runtime resolver or install tools."""
    candidate_provider = candidate_directories if candidate_provider is None else candidate_provider
    compatibility_checker = check_compatibility if compatibility_checker is None else compatibility_checker
    records = []
    for group in GROUPS:
        paths = candidate_provider(group)
        failures = []
        selected = None
        for folder in paths:
            result = compatibility_checker(group, folder)
            status = result.get("status")
            if status == "compatible":
                selected = {
                    "group": group, "label": LABELS[group],
                    "state": "Uyumlu aday", "version": result.get("version") or "",
                    "path": str(folder),
                    "detail": "Sistem aracı bulundu. Mevcut paketli sürüm hâlâ kendi araçlarını kullanır.",
                    "ready": True,
                }
                break
            failures.append(DETAILS.get(status, "Bileşen doğrulaması başarısız."))
        records.append(selected or {
            "group": group, "label": LABELS[group],
            "state": "Kontrol gerekli" if failures else "Bulunamadı",
            "version": "", "path": "",
            "detail": failures[-1] if failures else "Bilinen kurulum konumunda uygun araç bulunamadı.",
            "ready": False,
        })
    return records


def diagnostic_table_rows(records):
    """Map scan results to the existing four-column component table."""
    return [
        (entry["label"] + " (sistem)",
         entry["state"],
         ("Sürüm: " + entry["version"]) if entry["ready"] else "Harici medya aracı denetimi",
         entry["detail"],
         entry["path"])
        for entry in records
    ]
