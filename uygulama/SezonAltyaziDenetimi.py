"""Salt okunur sezon denetimi: mevcut eşleştirme ve kalite motorlarını kullanır.

Bu katman kaynak SRT'lere yazmaz, medya dosyası açmaz, VAD/Whisper çalıştırmaz.
Bölüm/kurgunun eşitliği yalnız dosya adıyla KANITLANMAZ; şüpheler raporlanır.
"""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import csv
import io
import json
import os

from AltyaziEsleme import VIDEO, episode, title, suffix_tags
from AltyaziMotoru import read_srt
from AltyaziKaliteRaporu import kalite_bulgulari
from AltyaziKarsilastirma import karsilastir
from EksikCeviriAnalizi import adaylari_bul

SCHEMA = 'mediasist.season-audit.v1'
LANG_TR = {'tr', 'tur', 'turkish'}
LANG_SOURCE = {'en', 'eng', 'english', 'de', 'deu', 'ger', 'fr', 'fra', 'fre',
               'es', 'spa', 'it', 'ita', 'ar', 'ara', 'ru', 'rus', 'pt', 'por',
               'ja', 'jpn', 'ko', 'kor', 'zh', 'chi', 'zho'}
_MEDIA = VIDEO | {'.srt'}
_MAX_SRT_SIZE = 12 * 1024 * 1024
MAX_SEASON_FILES = 100000
MAX_SEASON_DIRECTORIES = 50000


def language(path):
    """Açık dil etiketi yoksa tahminde bulunma."""
    tags = {part.lower() for part in suffix_tags(path).split('.') if part}
    if tags & LANG_TR and tags & LANG_SOURCE:
        return 'bilinmiyor'
    if tags & LANG_TR:
        return 'tr'
    if tags & LANG_SOURCE:
        return 'kaynak'
    return 'bilinmiyor'


def _check_cancel(cancel):
    return cancel is not None and cancel.is_set()


def _absolute_without_reparse(path):
    """Normalize a path while rejecting every symlink/junction component."""
    candidate = Path(os.path.abspath(os.fspath(path)))
    current = Path(candidate.anchor)
    for part in candidate.parts[1:]:
        current = current / part
        if current.is_symlink() or (hasattr(current, 'is_junction') and current.is_junction()):
            raise ValueError('Sezon yolu sembolik bağlantı veya junction içeremez.')
    return candidate


def _paths(folder, cancel, progress):
    original = Path(folder)
    if original.is_symlink() or (hasattr(original, "is_junction") and original.is_junction()):
        raise ValueError("Sezon kökü bağlantı olmamalıdır.")
    root = _absolute_without_reparse(original)
    if not root.is_dir() or root.is_symlink():
        raise ValueError('Sezon kökü normal bir klasör olmalıdır.')
    found = [];directory_count=0
    for parent, dirs, files in os.walk(root, followlinks=False):
        if _check_cancel(cancel):
            break
        directory_count+=1
        if directory_count>MAX_SEASON_DIRECTORIES:
            raise ValueError(f'Seçilen klasörde {MAX_SEASON_DIRECTORIES} klasör sınırı aşıldı; daha dar bir klasör seçin.')
        here = Path(parent)
        dirs[:] = sorted((d for d in dirs if not (here/d).is_symlink()
                          and not (hasattr(here/d, 'is_junction') and (here/d).is_junction())),
                         key=str.casefold)
        for filename in sorted(files, key=str.casefold):
            if _check_cancel(cancel):
                break
            path = here / filename
            if path.suffix.lower() in _MEDIA and path.is_file() and not path.is_symlink():
                if len(found)>=MAX_SEASON_FILES:
                    raise ValueError(f'Seçilen klasörde {MAX_SEASON_FILES} medya dosyası sınırı aşıldı; hiçbir dosya sessizce atlanmadı. Daha dar bir klasör seçin.')
                found.append(path)
        if progress:
            progress(f'Sezon taranıyor: klasör {directory_count}/{MAX_SEASON_DIRECTORIES} · '
                     f'medya adayı {len(found)}/{MAX_SEASON_FILES} · {here}')
    return root, found


def _read(path):
    if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
        raise ValueError('Bağlantılı dosya okunmaz.')
    if path.stat().st_size > _MAX_SRT_SIZE:
        raise ValueError('SRT boyutu 12 MB sınırını aşıyor.')
    _raw, cues = read_srt(path)
    return cues


def _identity(path):
    number = episode(path)
    if number is None:
        return None
    series = title(path)
    if not series:
        return None
    return (series, number[0], number[1], number[2])


def analyze_season(folder, cancel=None, progress=None):
    """Bölümleri tarar, güvenli CSV/JSON'a dönüştürülebilir sonuç döndürür."""
    root, paths = _paths(folder, cancel, progress)
    grouped = defaultdict(lambda: {'videos': [], 'tr': [], 'kaynak': [], 'bilinmiyor': []})
    issues = []
    for path in paths:
        if _check_cancel(cancel):
            break
        key = _identity(path)
        if key is None:
            issues.append({'type': 'kimlik_belirsiz', 'file': str(path),
                           'detail': 'Dizi ve bölüm kimliği güvenilir biçimde okunamadı.'})
            continue
        if path.suffix.lower() in VIDEO:
            grouped[key]['videos'].append(path)
        else:
            grouped[key][language(path)].append(path)
    rows = []
    for key in sorted(grouped):
        if _check_cancel(cancel):
            break
        assets = grouped[key]
        ident = f'{key[0]} S{key[1]:02}E{key[2]:02}' + (f'-E{key[3]:02}' if key[3] != key[2] else '')
        videos, tr, source, unknown = (assets[k] for k in ('videos','tr','kaynak','bilinmiyor'))
        row = {'episode': ident, 'videos': [str(p) for p in videos],
               'tr': [str(p) for p in tr], 'source': [str(p) for p in source],
               'unknown': [str(p) for p in unknown], 'quality': [],
               'missing_candidates': [], 'notes': [], 'status': 'inceleme'}
        if not videos:
            row['notes'].append('Video eksik')
        if not tr:
            row['notes'].append('Türkçe SRT eksik')
        if not source:
            row['notes'].append('Kaynak dil SRT eksik; eksik çeviri karşılaştırması yapılamaz')
        if unknown:
            row['notes'].append('Dil etiketi olmayan/çelişkili altyazı var; elle sınıflandırın')
        if len(videos)>1 or len(tr)>1 or len(source)>1:
            row['notes'].append('Aynı bölümde birden fazla aday var; farklı kurgu olabilir, otomatik eşleştirme yapılmadı')
        # Do not silently pair across different season directories/release variants.
        if len(videos)==1 and len(tr)==1:
            if videos[0].parent != tr[0].parent:
                row['notes'].append('Video ve Türkçe SRT farklı klasörde; kurgu eşleşmesi belirsiz')
            if len(source)==1 and source[0].parent != videos[0].parent:
                row['notes'].append('Kaynak SRT video ile farklı klasörde; kurgu eşleşmesi belirsiz')
        tr_cues = src_cues = None
        if len(tr)==1:
            try:
                tr_cues = _read(tr[0])
                for finding in kalite_bulgulari(tr_cues):
                    row['quality'].append({'type': finding.tur, 'severity': finding.onem,
                                           'start_ms': finding.baslangic_ms,
                                           'end_ms': finding.bitis_ms,
                                           'lines': [i+1 for i in finding.hedef_satirlari],
                                           'detail': finding.aciklama})
            except (ValueError, UnicodeError, OSError) as exc:
                row['notes'].append('Türkçe SRT incelenemedi: '+str(exc))
        if len(source)==1:
            try:
                src_cues = _read(source[0])
            except (ValueError, UnicodeError, OSError) as exc:
                row['notes'].append('Kaynak SRT incelenemedi: '+str(exc))
        if tr_cues is not None and src_cues is not None:
            safe_pair = (len(videos)==1 and len(tr)==1 and len(source)==1
                         and videos[0].parent==tr[0].parent==source[0].parent)
            if safe_pair:
                try:
                    matches = karsilastir(src_cues,tr_cues)
                    # Without verified edit/framerate identity, don't label gaps definite.
                    candidates = adaylari_bul(matches)
                    for candidate in candidates:
                        row['missing_candidates'].append({**candidate.as_dict(),
                            'classification': 'İnceleme adayı; doğrulanmış eksik çeviri değil'})
                except (ValueError, TypeError) as exc:
                    row['notes'].append('Karşılaştırma yapılamadı: '+str(exc))
            else:
                row['notes'].append('Bölüm sürümü belirsiz; eksik çeviri karşılaştırması atlandı')
        row['status'] = 'inceleme' if row['notes'] or row['quality'] or row['missing_candidates'] else 'uyarı_yok'
        rows.append(row)
        if progress:
            progress(f'Sezon denetleniyor: {len(rows)}/{len(grouped)} bölüm')
    return {'schema': SCHEMA, 'root': str(root), 'cancelled': _check_cancel(cancel),
            'summary': {'episodes': len(rows), 'videos': sum(len(r['videos']) for r in rows),
                        'tr_subtitles': sum(len(r['tr']) for r in rows),
                        'source_subtitles': sum(len(r['source']) for r in rows),
                        'quality_issues': sum(len(r['quality']) for r in rows),
                        'translation_candidates': sum(len(r['missing_candidates']) for r in rows),
                        'unmatched_files': len(issues)},
            'issues': issues, 'episodes': rows}


def report_json(result):
    if result.get('schema') != SCHEMA:
        raise ValueError('Geçersiz sezon raporu.')
    return json.dumps(result, ensure_ascii=False, indent=2)


def _csv_safe(value):
    """Protect spreadsheet readers from formula injection in user-controlled names."""
    text = str(value)
    if text.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')):
        return "'" + text
    return text


def report_csv(result):
    if result.get('schema') != SCHEMA:
        raise ValueError('Geçersiz sezon raporu.')
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(['Bölüm','Durum','Video','TR SRT','Kaynak SRT','Kalite uyarısı',
                     'Eksik çeviri adayı','Notlar'])
    for row in result['episodes']:
        writer.writerow([_csv_safe(x) for x in (row['episode'],row['status'],
                         '; '.join(row['videos']), '; '.join(row['tr']),
                         '; '.join(row['source']), len(row['quality']),
                         len(row['missing_candidates']), ' | '.join(row['notes']))])
    return output.getvalue()
