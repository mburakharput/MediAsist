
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

EXTENSIONS = {".mkv", ".mp4", ".m4v", ".ts", ".avi", ".wmv", ".mov", ".webm"}
KEEP = {"tr", "tur", "en", "eng"}
UNKNOWN = {"", "und", "unknown", "mul", "zxx"}

def find_mkvmerge():
    from BilesenYollari import find_tool
    executable=find_tool('mkvmerge')
    if executable:return executable
    raise FileNotFoundError("MKV bileşeni eksik; MediaSist paketini yeniden açın.")

def run(args, timeout=3600):
    result = subprocess.run(
        args, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
        timeout=timeout,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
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
    from SesIzAdlari import stored_code
    return stored_code(track)


def planning_language(track):
    from SesIzAdlari import inferred_language,stored_code
    return inferred_language(track) or stored_code(track)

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
        lang = planning_language(track)
        name = track.get("properties", {}).get("track_name", "")

        if lang in UNKNOWN:
            unclear.append(track)
        elif lang in KEEP and not is_sdh(track):
            kept.append(track)
        else:
            removed.append(track)

    # Yalnızca ilk normal Türkçe altyazı varsayılan.
    turkish = [
        t for t in kept if planning_language(t) in {"tr", "tur"}
    ]
    default_id = turkish[0]["id"] if turkish else None

    return kept, removed, unclear, default_id

def track_signature(data):
    return sorted(
        (t.get("type"), t.get("codec"))
        for t in data.get("tracks", [])
        if t.get("type") != "subtitles"
    )

def verify(mkvmerge, source_data, output, kept, default_id, audio_kept=None, audio_names=None):
    if not output.exists() or output.stat().st_size == 0:
        raise RuntimeError("Çıktı boş veya oluşturulamadı.")

    result = inspect(mkvmerge, output)

    if result.get("container", {}).get("type") != "Matroska":
        raise RuntimeError("Çıktı MKV olarak tanınmadı.")

    expected_data=source_data
    if audio_kept is not None or audio_names:
        if audio_kept is None:audio_kept=[t for t in source_data.get("tracks",[]) if t.get("type")=="audio"]
        audio_ids={t['id'] for t in audio_kept}
        expected_data=dict(source_data,tracks=[t for t in source_data.get('tracks',[]) if t.get('type')!='audio' or t['id'] in audio_ids])
        expected_audio=sorted((language(t),t.get('codec',''),t.get('properties',{}).get('audio_channels',0),(audio_names or {}).get(t['id'],t.get('properties',{}).get('track_name',''))) for t in audio_kept)
        actual_audio=sorted((language(t),t.get('codec',''),t.get('properties',{}).get('audio_channels',0),t.get('properties',{}).get('track_name','')) for t in result.get('tracks',[]) if t.get('type')=='audio')
        if expected_audio!=actual_audio:raise RuntimeError('Seçilen ses parçaları doğrulanamadı.')
    if track_signature(result) != track_signature(expected_data):
        raise RuntimeError("Video/ses veya diğer parçalar uyuşmuyor.")

    actual_subs = [
        t for t in result.get("tracks", [])
        if t.get("type") == "subtitles"
    ]

    expected_languages = sorted(language(t) for t in kept)
    actual_languages = sorted(language(t) for t in actual_subs)

    if expected_languages != actual_languages:
        raise RuntimeError("Altyazı dilleri doğrulanamadı.")

    if sorted((language(t),t.get('codec',''),t.get('properties',{}).get('track_name','')) for t in kept)!=sorted((language(t),t.get('codec',''),t.get('properties',{}).get('track_name','')) for t in actual_subs):
        raise RuntimeError('Altyazı etiketleri veya parça adları doğrulanamadı.')

    from SesIzAdlari import is_embedded
    if sorted(t.get('properties',{}).get('uid',0) for t in kept if is_embedded(t))!=sorted(t.get('properties',{}).get('uid',0) for t in actual_subs if is_embedded(t)):
        raise RuntimeError('Gömülü altyazı kimliği doğrulanamadı.')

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


def write_log(folder, status, source, detail="", enabled=True):
    if not enabled:
        return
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


def safe_log(folder, status, source, detail="", enabled=True):
    if not enabled:
        return
    try:
        write_log(folder, status, source, detail)
    except Exception:
        pass  # Recovery must continue even when the journal volume has failed.

def _write_log(folder, status, source, detail, enabled):
    if enabled:
        write_log(folder, status, source, detail)

def _safe_log(folder, status, source, detail, enabled):
    if enabled:
        safe_log(folder, status, source, detail)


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
    kept, removed, default_id, log_enabled=True, audio_kept=None, keep_backup=True, embed_subtitle=None, normalize_audio_names=False
):
    from GuvenliDosya import publish
    from Profiller import file_digest
    source = Path(source)
    initial_stat = source.stat()
    initial_hash = file_digest(source)
    folder = source.parent
    target = source.with_suffix(".mkv")

    if not source.is_file():
        raise FileNotFoundError(
            "Orijinal video bulunamadı."
        )

    # Taramadan sonra dosya değiştirilmiş olabilir.
    latest_data = inspect(mkvmerge, source)

    if source_signature(latest_data) != source_signature(data):
        _write_log(
            folder, "ATLANDI", source.name,
            "Dosya analiz sonrasında değişmiş.", log_enabled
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

    verify_kept=list(kept);verify_default=default_id
    external=None;external_raw=None;external_identity=None;embedded_temp_created=False
    embed_temporary=folder/f'.{source.stem}.{token}.embed.srt'
    if embed_subtitle:
        from AltyaziMotoru import read_srt
        external=Path(embed_subtitle['path'])
        if external.is_symlink() or external.suffix.lower()!='.srt' or external.stat().st_size>20*1024*1024:raise ValueError('Geçersiz harici SRT.')
        external_raw,_=read_srt(external)
        import hashlib
        if hashlib.sha256(external_raw).hexdigest()!=embed_subtitle['hash']:raise ValueError('Harici altyazı planlamadan sonra değişti.')
        external_identity=(external.stat().st_size,external.stat().st_mtime_ns)
        external_info=inspect(mkvmerge,external)
        external_tracks=[t for t in external_info.get('tracks',[]) if t.get('type')=='subtitles']
        if len(external_tracks)!=1:raise ValueError('Harici altyazıda tek bir metin parçası bulunmalı.')
        from SesIzAdlari import embedded_uid
        external_track=dict(external_tracks[0],id=-1,properties=dict(external_tracks[0].get('properties',{}),language='tur',language_ietf='tr',default_track=True,track_name='',uid=embedded_uid(embed_subtitle['hash'])))
        verify_kept.append(external_track);verify_default=-1
        # The external Turkish subtitle takes the sole default flag.
        default_id=None

    args = [mkvmerge, "-o", str(temporary)]
    if audio_kept is not None:
        source_audio={t['id']:t for t in data.get('tracks',[]) if t.get('type')=='audio'}
        selected_ids=[t['id'] for t in audio_kept]
        if len(set(selected_ids))!=len(selected_ids) or not set(selected_ids)<=set(source_audio):raise ValueError('Geçersiz ses seçimi.')
        if source_audio and not audio_kept:raise ValueError('En az bir ses parçası korunmalı.')
        if any(source_audio[t['id']]!=t for t in audio_kept):raise ValueError('Ses parçası bilgileri değişti.')
        if audio_kept:
            args += ['--audio-tracks',','.join(map(str,selected_ids))]
            default_audio=next((t['id'] for t in audio_kept if t.get('properties',{}).get('default_track')),selected_ids[0])
            for t in audio_kept:args+=['--default-track-flag',f"{t['id']}:{'yes' if t['id']==default_audio else 'no'}"]
        else:args+=['--no-audio']

    import copy
    from SesIzAdlari import metadata_changes,embedded_uid,GROUPS
    selected_audio=audio_kept if audio_kept is not None else [t for t in data.get('tracks',[]) if t.get('type')=='audio']
    changes=metadata_changes(data,list(selected_audio)+list(kept)) if normalize_audio_names else dict(names={},languages={},uids={})
    for option,field in [('--track-name','names'),('--language','languages')]:
        for track_id,value in changes[field].items():args += [option,f'{track_id}:{value}']
    def expected_track(track):
        t=copy.deepcopy(track);p=t.setdefault('properties',{});i=t.get('id')
        if i in changes['names']:p['track_name']=changes['names'][i]
        if i in changes['languages']:
            code=changes['languages'][i];ietf=next((codes.split()[0] for codes in GROUPS if code in codes.split()),code)
            p.update(language=code,language_ietf=ietf)
        if i in changes['uids']:p['uid']=changes['uids'][i]
        return t
    verification_data=dict(data,tracks=[expected_track(t) for t in data.get('tracks',[])])
    verify_kept=[expected_track(t) for t in verify_kept]
    verify_audio_kept=[expected_track(t) for t in selected_audio] if normalize_audio_names or audio_kept is not None else None
    audio_names={i:n for i,n in changes['names'].items() if i in {t['id'] for t in selected_audio}}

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

    _write_log(
        folder, "BAŞLADI", source.name,
        f"Geçici: {temporary.name}; "
        f"Yedek: {backup.name}", log_enabled
    )

    original_moved = False
    replacement_done = False

    try:
        if external is not None:
            from SrtBicimi import decode
            from GuvenliDosya import exclusive_write
            text,_=decode(external_raw);exclusive_write(embed_temporary,text.encode('utf-8-sig'));embedded_temp_created=True
            args+=['--sub-charset','0:UTF-8','--language','0:tur','--track-name','0:','--default-track-flag','0:yes',str(embed_temporary)]
        result = run(args)
        if external is not None:
            if (external.stat().st_size,external.stat().st_mtime_ns)!=external_identity or external.read_bytes()!=external_raw:
                raise RuntimeError('Harici altyazı işlem sırasında değişti; video değiştirilmedi.')

        if result.returncode != 0:
            raise RuntimeError(
                "MKVToolNix uyarı/hata verdi. "
                "Otomatik değiştirme iptal edildi."
            )

        # Private duplicate marker: track UID, never a visible language/name field.
        if changes['uids'] or external is not None:
            from BilesenYollari import find_tool
            editor=find_tool('mkvpropedit')
            if not editor:raise FileNotFoundError('Paket içindeki MKV etiket aracı bulunamadı.')
            edits=[editor,str(temporary)]
            for track_id,uid in changes['uids'].items():
                old_uid=next(t.get('properties',{}).get('uid') for t in data['tracks'] if t['id']==track_id)
                if not isinstance(old_uid,int) or old_uid<=0:raise ValueError('Altyazı kimliği doğrulanamadı.')
                edits += ['--edit',f'track:@{old_uid}','--set',f'track-uid={uid}']
            if external is not None:edits += ['--edit',f'track:s{len(kept)+1}','--set',f"track-uid={embedded_uid(embed_subtitle['hash'])}"]
            edited=run(edits)
            if edited.returncode!=0:raise RuntimeError('Geçici MKV altyazı kimliği yazılamadı: '+edited.stdout)

        # Oluşturulan dosyanın parça yapısını doğrula.
        if audio_names:
            verify(mkvmerge,verification_data,temporary,verify_kept,verify_default,audio_kept=verify_audio_kept,audio_names=audio_names)
        elif verify_audio_kept is None:
            verify(mkvmerge,verification_data,temporary,verify_kept,verify_default)
        else:
            verify(mkvmerge,verification_data,temporary,verify_kept,verify_default,audio_kept=verify_audio_kept)

        with open(temporary, "rb+") as handle:
            os.fsync(handle.fileno())
        current = source.stat()
        if (initial_stat.st_size, initial_stat.st_mtime_ns, initial_stat.st_ctime_ns) != (current.st_size, current.st_mtime_ns, current.st_ctime_ns) or file_digest(source) != initial_hash:
            raise RuntimeError('Kaynak işlem sırasında değişti; yeni çıktı uygulanmadı.')
        _write_log(folder, "DOĞRULANDI", source.name, temporary.name, log_enabled)

        # Orijinal dosyayı geçici yedeğe taşı.
        publish(source, backup)
        original_moved = True
        if file_digest(backup)!=initial_hash:raise RuntimeError('Kaynak yedekleme anında değişti; orijinal geri alınıyor.')

        _write_log(
            folder, "YEDEKLENDİ", source.name,
            backup.name, log_enabled
        )

        # Doğrulanmış MKV'yi hedef yerine taşı.
        publish(temporary, target)
        replacement_done = True

        # Yerine koyduktan sonra da kontrol et.
        if audio_names:
            verify(mkvmerge,verification_data,target,verify_kept,verify_default,audio_kept=verify_audio_kept,audio_names=audio_names)
        elif verify_audio_kept is None:
            verify(mkvmerge,verification_data,target,verify_kept,verify_default)
        else:
            verify(mkvmerge,verification_data,target,verify_kept,verify_default,audio_kept=verify_audio_kept)

        _write_log(
            folder, "TAMAMLANDI", source.name,
            f"Yeni dosya: {target.name}", log_enabled
        )

        if keep_backup:
            _safe_log(folder, 'YEDEK KORUNDU', source.name, backup.name, log_enabled)
        else:
            # Only this transaction's original, after both output verifications.
            backup.unlink()
            _safe_log(folder, 'GEÇİCİ YEDEK KALDIRILDI', source.name, backup.name, log_enabled)

        return target

    except Exception as exc:
        _safe_log(folder, "HATA", source.name, str(exc), log_enabled)

        # Orijinal taşındıysa geri getirmeyi dene.
        if original_moved and backup.exists():
            try:
                if replacement_done and target.exists():
                    # Hatalı hedefi ayrı konuma taşı.
                    failed = folder / (
                        f".{source.stem}.{token}.failed.mkv"
                    )
                    publish(target, failed)

                if not source.exists():
                    publish(backup, source)

                _safe_log(folder, "GERİ ALINDI", source.name, "", log_enabled)

            except Exception as restore_error:
                _safe_log(
                    folder, "KRİTİK KURTARMA", source.name,
                    f"Yedek: {backup.name}; "
                    f"Hata: {restore_error}", log_enabled
                )

                raise RuntimeError(
                    "Otomatik kurtarma başarısız. "
                    f"Yedek dosya konumunu kontrol et: "
                    f"{backup}"
                ) from restore_error

        raise

    finally:
        if embedded_temp_created:
            try:embed_temporary.unlink(missing_ok=True)
            except OSError:pass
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
