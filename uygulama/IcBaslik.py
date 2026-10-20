import shutil
import subprocess
from pathlib import Path


def esitle(path):
    path = Path(path)
    if path.suffix.lower() != ".mkv":
        return "Tamamlandı — iç başlık yalnız MKV için destekleniyor"

    candidates = [
        shutil.which("mkvpropedit"),
        r"C:\Program Files\MKVToolNix\mkvpropedit.exe",
        r"C:\Program Files (x86)\MKVToolNix\mkvpropedit.exe",
    ]
    executable = next(
        (value for value in candidates if value and Path(value).is_file()),
        None,
    )
    if not executable:
        return "Adlandırıldı — iç başlık güncellenemedi: mkvpropedit bulunamadı"

    try:
        result = subprocess.run(
            [
                executable,
                str(path),
                "--edit", "info",
                "--set", "title=" + path.stem,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0:
            return "Adlandırıldı — iç başlık güncellenemedi; dosyayı kontrol edin"
        return "Tamamlandı — iç başlık eşitlendi"
    except Exception as exc:
        return "Adlandırıldı — iç başlık güncellenemedi: " + str(exc)
