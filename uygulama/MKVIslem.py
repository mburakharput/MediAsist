
import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from tkinter import Tk, filedialog
from datetime import datetime
import traceback

EXTENSIONS = {".mkv", ".mp4", ".m4v", ".ts", ".avi", ".wmv"}
KEEP = {"tr", "tur", "en", "eng"}
UNKNOWN = {"", "und", "unknown", "mul", "zxx"}

def find_mkvmerge():
    candidates = [
        shutil.which("mkvmerge"),
        r"C:\Program Files\MKVToolNix\mkvmerge.exe",
        r"C:\Program Files (x86)\MKVToolNix\mkvmerge.exe"
    ]
    for item in candidates:
        if item and Path(item).is_file():
            return str(item)
    raise FileNotFoundError("mkvmerge.exe bulunamadı.")

def run(args, timeout=3600):
    result = subprocess.run(
        args, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
        timeout=timeout
    )
    if result.returncode not in (0, 1):
        raise RuntimeError(
            (result.stderr or result.stdout)[-1500:]
        )
    return result

def inspect(mkvmerge, path):
    result = run([mkvmerge, "-J", str(path)], 120)
    if result.returncode != 0:
        raise RuntimeError(
            "Dosya inceleme uyarısı: " + result.stderr[-500:]
        )
    return json.loads(result.stdout)

def language(track):
    props = track.get("properties", {})
    raw = (
        props.get("language_ietf")
        or props.get("language")
        or "und"
    ).lower()
    return raw.split("-")[0]

def is_sdh(track):
    props = track.get("properties", {})
    name = props.get("track_name") or ""
    return (
        bool(props.get("hearing_impaired"))
        or bool(props.get("text_descriptions"))
        or bool(re.search(
            r"(?i)(?:\bSDH\b|\bCC\b|"
            r"closed[\s._-]*captions?|"
            r"hearing[\s._-]*impaired)",
            name
        ))
    )

def plan(data):
    subtitles = [
        t for t in data.get("tracks", [])
        if t.get("type") == "subtitles"
    ]

    kept = []
    removed = []
    unclear = []

    for track in subtitles:
        lang = language(track)
        name = track.get("properties", {}).get("track_name", "")

        if lang in UNKNOWN:
            unclear.append(track)
        elif lang in KEEP and not is_sdh(track):
            kept.append(track)
        else:
            removed.append(track)

    # Yalnızca ilk normal Türkçe altyazı varsayılan.
    turkish = [
        t for t in kept if language(t) in {"tr", "tur"}
    ]
    default_id = turkish[0]["id"] if turkish else None

    return kept, removed, unclear, default_id

def track_signature(data):
    return sorted(
        (t.get("type"), t.get("codec"))
        for t in data.get("tracks", [])
        if t.get("type") != "subtitles"
    )

def verify(mkvmerge, source_data, output, kept, default_id):
    if not output.exists() or output.stat().st_size == 0:
        raise RuntimeError("Çıktı boş veya oluşturulamadı.")

    result = inspect(mkvmerge, output)

    if result.get("container", {}).get("type") != "Matroska":
        raise RuntimeError("Çıktı MKV olarak tanınmadı.")

    if track_signature(result) != track_signature(source_data):
        raise RuntimeError("Video/ses veya diğer parçalar uyuşmuyor.")

    actual_subs = [
        t for t in result.get("tracks", [])
        if t.get("type") == "subtitles"
    ]

    expected_languages = sorted(language(t) for t in kept)
    actual_languages = sorted(language(t) for t in actual_subs)

    if expected_languages != actual_languages:
        raise RuntimeError("Altyazı dilleri doğrulanamadı.")

    if len(actual_subs) != len(kept):
        raise RuntimeError("Altyazı sayısı uyuşmuyor.")

    expected_codecs = sorted(t.get("codec") for t in kept)
    actual_codecs = sorted(t.get("codec") for t in actual_subs)
    if expected_codecs != actual_codecs:
        raise RuntimeError("Altyazı kodekleri uyuşmuyor.")

    defaults = [
        t for t in actual_subs
        if t.get("properties", {}).get("default_track", False)
    ]

    if default_id is not None:
        if len(defaults) != 1:
            raise RuntimeError("Varsayılan altyazı doğrulanamadı.")
        if language(defaults[0]) not in {"tr", "tur"}:
            raise RuntimeError("Varsayılan altyazı Türkçe değil.")
    elif defaults:
        raise RuntimeError("İstenmeyen varsayılan altyazı var.")

    source_attachments = len(source_data.get("attachments") or [])
    output_attachments = len(result.get("attachments") or [])
    if source_attachments != output_attachments:
        raise RuntimeError("MKV ekleri uyuşmuyor.")

    # Varsa bölüm işareti sayısını da karşılaştır.
    source_chapters = source_data.get("chapters") or []
    output_chapters = result.get("chapters") or []
    if source_chapters != output_chapters:
        raise RuntimeError("Chapter bilgileri uyuşmuyor.")


def write_log(folder, status, source, detail=""):
    log_file = folder / "DiziAdlandirici_islem.log"

    timestamp = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    detail = str(detail).replace("\n", " ")

    line = (
        f"[{timestamp}] {status} | "
        f"{source} | {detail}\n"
    )

    with open(log_file, "a", encoding="utf-8") as log:
        log.write(line)
        log.flush()
        os.fsync(log.fileno())


def source_signature(data):
    # Dosyanın analiz sırasında görülen yapısı.
    return json.dumps(
        {
            "tracks": data.get("tracks", []),
            "chapters": data.get("chapters", []),
            "attachments": data.get("attachments", []),
            "container": data.get("container", {})
        },
        sort_keys=True,
        default=str
    )


def process(
    mkvmerge, source, data,
    kept, removed, default_id
):
    source = Path(source)
    folder = source.parent
    target = source.with_suffix(".mkv")

    if not source.is_file():
        raise FileNotFoundError(
            "Orijinal video bulunamadı."
        )

    # Taramadan sonra dosya değiştirilmiş olabilir.
    latest_data = inspect(mkvmerge, source)

    if source_signature(latest_data) != source_signature(data):
        write_log(
            folder, "ATLANDI", source.name,
            "Dosya analiz sonrasında değişmiş."
        )
        raise RuntimeError(
            "Dosya yeniden analiz edilmeli."
        )

    # Çıktı farklı dosya olacaksa mevcut MKV'yi koru.
    if target != source and target.exists():
        raise FileExistsError(
            "Aynı isimli MKV zaten mevcut."
        )

    token = uuid.uuid4().hex[:12]

    temporary = folder / (
        f".{source.stem}.{token}.temp.mkv"
    )

    backup = folder / (
        f".{source.name}.{token}.backup"
    )

    if temporary.exists() or backup.exists():
        raise RuntimeError(
            "Geçici dosya adı çakışması."
        )

    free = shutil.disk_usage(folder).free
    required = int(source.stat().st_size * 1.1) + 100_000_000

    if free < required:
        raise RuntimeError(
            "Güvenli işlem için boş disk alanı yetersiz."
        )

    args = [mkvmerge, "-o", str(temporary)]

    if kept:
        ids = ",".join(
            str(track["id"]) for track in kept
        )
        args += ["--subtitle-tracks", ids]

        for track in kept:
            is_default = track["id"] == default_id

            args += [
                "--default-track-flag",
                f"{track['id']}:"
                f"{'yes' if is_default else 'no'}"
            ]
    else:
        args += ["--no-subtitles"]

    args.append(str(source))

    write_log(
        folder, "BAŞLADI", source.name,
        f"Geçici: {temporary.name}; "
        f"Yedek: {backup.name}"
    )

    original_moved = False
    replacement_done = False

    try:
        result = run(args)

        if result.returncode != 0:
            raise RuntimeError(
                "MKVToolNix uyarı/hata verdi. "
                "Otomatik değiştirme iptal edildi."
            )

        # Oluşturulan dosyanın parça yapısını doğrula.
        verify(
            mkvmerge, data, temporary,
            kept, default_id
        )

        # MKV verisini diske yazdırmaya çalış.
        
        # Oluşturulan MKV dosyasının okunabildiğini kontrol et.
        with open(temporary, "rb") as handle:
            if not handle.read(4):
                raise RuntimeError(
                    "Geçici MKV dosyası okunamıyor."
                )

        write_log(
            folder, "DOĞRULANDI", source.name,
            f"Yeni dosya: {temporary.name}"
        )


        write_log(
            folder, "DOĞRULANDI", source.name,
            f"Yeni dosya: {temporary.name}"
        )

        # Orijinal dosyayı geçici yedeğe taşı.
        os.replace(source, backup)
        original_moved = True

        write_log(
            folder, "YEDEKLENDİ", source.name,
            backup.name
        )

        # Doğrulanmış MKV'yi hedef yerine taşı.
        os.replace(temporary, target)
        replacement_done = True

        # Yerine koyduktan sonra da kontrol et.
        verify(
            mkvmerge, data, target,
            kept, default_id
        )

        write_log(
            folder, "TAMAMLANDI", source.name,
            f"Yeni dosya: {target.name}"
        )

        # İşlem tamamlandı. Eski kopyayı temizle.
        try:
            backup.unlink()

            write_log(
                folder, "YEDEK SİLİNDİ", source.name,
                backup.name
            )
        except OSError as exc:
            write_log(
                folder, "YEDEK KORUNDU", source.name,
                str(exc)
            )

        return target

    except Exception as exc:
        write_log(
            folder, "HATA", source.name,
            str(exc)
        )

        # Orijinal taşındıysa geri getirmeyi dene.
        if original_moved and backup.exists():
            try:
                if replacement_done and target.exists():
                    # Hatalı hedefi ayrı konuma taşı.
                    failed = folder / (
                        f".{source.stem}.{token}.failed.mkv"
                    )
                    os.replace(target, failed)

                if not source.exists():
                    os.replace(backup, source)

                write_log(
                    folder, "GERİ ALINDI", source.name
                )

            except Exception as restore_error:
                write_log(
                    folder, "KRİTİK KURTARMA", source.name,
                    f"Yedek: {backup.name}; "
                    f"Hata: {restore_error}"
                )

                raise RuntimeError(
                    "Otomatik kurtarma başarısız. "
                    f"Yedek dosya konumunu kontrol et: "
                    f"{backup}"
                ) from restore_error

        raise

    finally:
        # Yalnızca oluşturulmuş geçici çıktıyı sil.
        # Yedek dosyalar burada asla silinmez.
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass

def main():
    root = Tk()
    root.withdraw()

    folder = filedialog.askdirectory(
        title="İşlenecek arşiv klasörünü seç"
    )
    root.destroy()

    if not folder:
        return

    mkvmerge = find_mkvmerge()

    files = sorted(
        p for p in Path(folder).rglob("*")
        if p.is_file()
        and p.suffix.lower() in EXTENSIONS
        and ".temp." not in p.name.lower()
    )

    jobs = []
    review = []
    skipped = []

    print(f"\nBulunan video dosyası: {len(files)}")

    for path in files:
        try:
            data = inspect(mkvmerge, path)
            kept, removed, unclear, default_id = plan(data)

            if unclear:
                review.append(path)
                print("KONTROL GEREKLİ:", path.name)
                continue

            subs = [
                t for t in data.get("tracks", [])
                if t.get("type") == "subtitles"
            ]

            defaults = [
                t for t in subs
                if t.get("properties", {}).get("default_track")
            ]

            default_correct = (
                (default_id is None and not defaults)
                or (
                    default_id is not None
                    and len(defaults) == 1
                    and defaults[0]["id"] == default_id
                )
            )

            if (
                path.suffix.lower() == ".mkv"
                and not removed
                and default_correct
            ):
                skipped.append(path)
                continue

            print(
                f"HAZIR: {path.name} | "
                f"Koru: {len(kept)} | "
                f"Çıkar: {len(removed)}"
            )
            jobs.append(
                (path, data, kept, removed, default_id)
            )

        except Exception as exc:
            print("ANALİZ HATASI:", path.name, exc)
            review.append(path)

    print("\n" + "=" * 55)
    print("İşlem bekleyen:", len(jobs))
    print("Zaten uygun:", len(skipped))
    print("Elle kontrol:", len(review))
    print("=" * 55)

    if not jobs:
        input("\nÇıkmak için Enter...")
        return

    answer = input(
        "\nTüm uygun dosyalar işlensin mi? (EVET/HAYIR): "
    )

    if answer.strip().upper() != "EVET":
        print("İşlem iptal edildi.")
        input("Çıkmak için Enter...")
        return

    success = 0
    failed = []

    for index, job in enumerate(jobs, 1):
        path, data, kept, removed, default_id = job
        print(f"\n[{index}/{len(jobs)}] {path.name}")

        try:
            target = process(
                mkvmerge, path, data,
                kept, removed, default_id
            )
            success += 1
            print("TAMAMLANDI:", target.name)
        except Exception as exc:
            failed.append(path)
            print("HATA:", exc)

    print("\nİŞLEM ÖZETİ")
    print("Başarılı:", success)
    print("Hatalı:", len(failed))
    print("Kontrol gereken:", len(review))
    print("Zaten uygun:", len(skipped))
    print(
        "\nNot: Teknik parça doğrulaması yapıldı; "
        "tam video oynatma testi yapılmadı."
    )
    input("\nÇıkmak için Enter...")

if __name__ == "__main__":
    main()
