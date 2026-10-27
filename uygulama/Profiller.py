"""MediAsist profile rendering and conservative, journalled file operations."""
import json
import errno
import hashlib
import os
import re
import shutil
import subprocess
import string
import uuid
from collections import Counter
from pathlib import Path
from datetime import datetime

FIELDS = {'title': 'Dizi / film adı', 'year': 'Yıl', 'episode': 'Sezon ve bölüm',
          'episode_title': 'Bölüm adı', 'resolution': 'Çözünürlük', 'bit': 'Bit',
          'source': 'Yayın türü', 'codec': 'Video kodeki', 'group': 'Yayıncı',
          'season_code': 'Sezon (S01)', 'episode_code': 'Bölüm (E01)',
          'audio': 'Ses kodeki', 'channels': 'Ses kanalı (2CH / 6CH)', 'language': 'Dil',
          'hdr': 'HDR / Dolby Vision', 'edition': 'Film sürümü'}
DEFAULTS = {
    'Dizi': {'fields': ['title', 'episode', 'episode_title', 'resolution', 'bit', 'source', 'channels', 'codec', 'group'], 'separator': '.', 'folder': 'Dizi ve sezon'},
    'Film': {'fields': ['title', 'year', 'resolution', 'bit', 'source', 'channels', 'codec', 'group'], 'separator': '.', 'folder': 'Klasörleme yok'},
}
SINGLE_FOLDER = 'Mini dizi / tek sezon / belgesel'
FOLDER_PRESETS = {
    SINGLE_FOLDER: ('{title} ({year})', ''),
    'Özel Arşiv Formatım': ('{title} ({series_years})', '{title} {season} ({season_years})'),
    'Standart Sezon Düzeni': ('{title}', 'Season {season_number}'),
    'Türkçe Klasörleme': ('{title}', 'Sezon {season_number}'),
    'Kompakt Düzen': ('{title}', '{season}'),
}
FOLDERS = ['Klasörleme yok', 'Yalnız dizi', 'Dizi ve sezon', 'Yalnız sezon', *FOLDER_PRESETS, 'Özel şablon']
TEMPLATE_FIELDS = {'title', 'year', 'season', 'season_number', 'series_years', 'season_years', 'start_year', 'end_year', 'season_first', 'season_last'}
META = ['title', 'year', 'season', 'number', 'number_last', 'episode_title', 'resolution', 'bit', 'source', 'codec', 'group', 'audio', 'channels', 'language', 'hdr', 'edition', 'start_year', 'end_year', 'season_first', 'season_last']
LABELS = dict(FIELDS, season='Sezon (0 = özel)', number='Bölüm numarası', start_year='Dizi başlangıç yılı', end_year='Dizi bitiş yılı', season_first='Sezon ilk yayın yılı', season_last='Sezon son yayın yılı')
LABELS['number_last'] = 'Son bölüm (çok bölümlü dosya)'

DEFAULTS.update({
    'Sade Dizi': dict(fields=['title', 'episode'], separator=' - ', folder='Klasörleme yok'),
    'Teknik Ayrıntılı': dict(fields=['title', 'episode', 'episode_title', 'resolution', 'bit', 'codec', 'audio', 'channels', 'hdr'], separator=' - ', folder='Özel Arşiv Formatım'),
    'Kişisel Arşivim': dict(fields=['title', 'year', 'episode', 'episode_title'], separator=' - ', folder='Özel Arşiv Formatım', year_parentheses=True),
})

def media_name(value):
    """Sanitize metadata, never paths or user templates; keep original lookup names."""
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', ' ', str(value))
    value = re.sub(r'\s+', ' ', value).strip().rstrip('. ')
    if not value:
        raise ValueError('Ad geçerli bir dosya adı içermiyor')
    if re.match(r'^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\.|$)', value, re.I):
        value = '_' + value
    return value


def component(value):
    value = str(value).strip()
    if not value or value in {'.', '..'} or re.search(r'[<>:"/\\|?*\x00-\x1f]', value) or value.endswith(('.', ' ')):
        raise ValueError('Geçersiz Windows dosya / klasör adı: ' + value)
    if re.match(r'^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\.|$)', value, re.I):
        raise ValueError('Windows tarafından ayrılmış ad: ' + value)
    if len(value) > 240:
        raise ValueError('Dosya / klasör adı çok uzun')
    return value

def release_group(path):
    stem=Path(path).stem
    # Bracketed release-group labels may include underscores, e.g. -[i_c].
    match=re.search(r'(?:-|[. _])\[([A-Za-z0-9][A-Za-z0-9_-]*)\]$', stem)
    if match:return '[' + match.group(1) + ']'
    match=re.search(r'-([A-Za-z0-9][A-Za-z0-9_]*)$',stem)
    if match:return match.group(1)
    # MediAsist profiles also write the publisher after the chosen separator.
    match=re.search(r'(?i)(?:x26[45]|HEVC|AVC|AV1|H\.?26[45]|\d{1,2}CH)(?:[. _]+| - )([A-Za-z][A-Za-z0-9]*)$',stem)
    if not match:return ''
    value=match.group(1)
    if re.fullmatch(r'(?i)(?:HEVC|AVC|AV1|HDR|HDR10|DV|DoVi|AAC|AC3|DTS|x26[45]|H26[45])',value):return ''
    return value

def codec_label(value):
    value=str(value).strip()
    if re.fullmatch(r'x265(?:[. _-]+HEVC)?',value,re.I):return 'x265 HEVC'
    if re.fullmatch(r'x264(?:[. _-]+AVC)?',value,re.I):return 'x264 AVC'
    return value

def video_properties(path):
    """Read actual primary video stream; never guess missing bit depth."""
    from BilesenYollari import find_tool
    executable = find_tool('ffprobe')
    if not executable or not Path(path).is_file():
        return {}
    try:
        result = subprocess.run(
            [executable, '-v', 'error', '-select_streams', 'v:0',
             '-show_entries', 'stream=width,height,pix_fmt,bits_per_raw_sample,field_order',
             '-of', 'json', str(path)], capture_output=True, text=True,
            encoding='utf-8', errors='replace', timeout=12,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode:
            return {}
        streams = json.loads(result.stdout).get('streams', [])
        if not streams:
            return {}
        v = streams[0]
        height = int(v.get('height') or 0)
        width = int(v.get('width') or 0)
        properties = {}
        if height and width:
            typical = ((4320, '4320'), (2160, '2160'), (1440, '1440'),
                       (1080, '1080'), (720, '720'), (576, '576'), (480, '480'))
            size = next((label for h, label in typical if height >= h), str(height))
            interlaced = v.get('field_order') in ('tt', 'bb', 'tb', 'bt')
            properties['resolution'] = size + ('i' if interlaced else 'p')
        bit_value = str(v.get('bits_per_raw_sample') or '').strip()
        bit = int(bit_value) if bit_value.isdigit() else 0
        pix = str(v.get('pix_fmt') or '').lower()
        if not bit:
            match = re.search(r'(?:p|gray|gbrp)(9|10|12|14|16)(?:le|be)?$', pix)
            if match:
                bit = int(match.group(1))
            elif pix in {'yuv420p','yuv422p','yuv444p','yuvj420p','yuvj422p','yuvj444p',
                         'nv12','nv21','rgb24','bgr24','gray','rgba','bgra'}:
                bit = 8
        if bit:
            properties['bit'] = str(bit) + 'bit'
        return properties
    except (OSError, ValueError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return {}

def metadata(path, kind):
    stem = Path(path).stem
    data = dict.fromkeys(META, '')
    ep = re.search(r'(?i)(?<![A-Za-z0-9])(?:S(\d{1,2}))?E(\d{1,3})((?:-?E\d{1,3}|-\d{1,3})*)(?!\d)', stem) if kind == 'Dizi' else None
    if ep:
        trailing = ep.group(3)
        if trailing:
            numbers = [int(ep.group(2))] + [int(n) for n in re.findall(r'\d+', trailing)]
            if numbers != list(range(numbers[0], numbers[-1]+1)) and not (len(numbers)==2 and trailing.startswith('-') and numbers[-1]>numbers[0]):
                raise ValueError('Bölüm listesi kesintisiz artan bir aralık olmalı')
            data['number_last'] = str(numbers[-1])
    year = re.search(r'\b((?:19|20)\d{2})\b', stem)
    tech_start = re.search(r'(?i)(?:^|[. _-])(?:\d{3,4}p|\d+bit|WEBRip|WEB-DL|BluRay|x26[45])', stem)
    cut = min([m.start() for m in [ep, year, tech_start] if m] or [len(stem)])
    data['title'] = re.sub(r'[._]+', ' ', stem[:cut]).strip(' ()-')
    data['year'] = year.group(1) if year else ''
    if ep:
        data.update(season=ep.group(1) or '01', number=ep.group(2))
    patterns = {'resolution': r'(?i)\b(\d{3,4}p|4K|8K)\b', 'bit': r'(?i)\b((?:8|10|12)bit)\b',
                'source': r'(?i)\b(WEB-DL|WEBRip|BluRay|BDRip|HDTV|DVDRip)\b',
                'codec': r'(?i)\b(x26[45]|H\.?26[45]|HEVC|AVC|AV1)\b',
                'audio': r'(?i)\b(TrueHD|DTS(?:-HD)?|AAC|AC3|EAC3|DDP|Atmos)\b',
                'channels': r'(?i)(?<!\d)([257]\.1|\d{1,2}CH)(?!\d)',
                'hdr': r'(?i)\b(HDR10\+|HDR10|HDR|DoVi|DV)(?!\w)'}
    for key, pattern in patterns.items():
        match = re.search(pattern, stem)
        if match:
            data[key] = match.group(1)
    data['codec'] = codec_label(data['codec'])
    # Filename metadata wins; fill only values absent from the name.
    if not data['bit'] or not data['resolution']:
        actual = video_properties(path)
        for field in ('resolution', 'bit'):
            if not data[field] and actual.get(field):
                data[field] = actual[field]
    data['group'] = release_group(path)
    if ep:
        tail = stem[ep.end():]
        tech = re.search(r'(?i)(?:\d{3,4}p|\d+bit|WEB|BluRay|HDTV|x26[45]|HEVC|AVC|AAC|DTS|HDR|DoVi)', tail)
        data['episode_title'] = re.sub(r'[._]+', ' ', tail[:tech.start()] if tech else tail).strip(' -')
    return data

def render_folder(template, values):
    if not template:
        return ''
    for literal, field, spec, conversion in string.Formatter().parse(template):
        if field is not None:
            if field not in TEMPLATE_FIELDS or spec or conversion:
                raise ValueError('Şablonda desteklenmeyen alan: ' + str(field))
            if not str(values.get(field, '')).strip():
                raise ValueError('Klasör şablonu için eksik bilgi: ' + field)
    return component(template.format_map(values))

def year_range(first, last, label):
    if not re.fullmatch(r'\d{4}', first) or (last and not re.fullmatch(r'\d{4}', last)):
        raise ValueError(label + ': yayın yıllarını girin')
    if last and int(last) < int(first):
        raise ValueError(label + ': son yıl ilk yıldan küçük')
    return first if first == last else first + '–' + last

def target_for(path, data, profile, kind):
    data = dict(data)
    for field in ('title', 'episode_title'):
        if str(data.get(field, '')).strip():
            data[field] = media_name(data[field])
    values = dict(data)
    if kind == 'Dizi':
        if not str(data['season']).isdigit() or not str(data['number']).isdigit():
            raise ValueError('Sezon ve bölüm bilgisi gerekli')
        season, number = int(data['season']), int(data['number'])
        if not 0 <= season <= 99 or not 0 <= number <= 999:
            raise ValueError('Sezon 0–99, bölüm 0–999 aralığında olmalı')
        last = str(data.get('number_last', '')).strip()
        if last and (not last.isdigit() or not number < int(last) <= 999):
            raise ValueError('Son bölüm ilk bölümden büyük, en çok 999 olmalı')
        values['season_code'] = f'S{season:02}'
        values['episode_code'] = f'E{number:02}' + (f'-E{int(last):02}' if last else '')
        values['episode'] = values['season_code'] + values['episode_code']
    else:
        values['episode'] = ''
        for field in ['season_code', 'episode_code', 'episode_title']:
            values[field] = ''
    if profile.get('year_parentheses') and values.get('year'):
        values['year'] = '(' + values['year'] + ')'
    if not data['title'].strip():
        raise ValueError('Dizi / film adı gerekli')
    fields = profile['fields']
    if not fields or len(fields) != len(set(fields)) or any(k not in FIELDS for k in fields):
        raise ValueError('Geçersiz profil alanları')
    if 'episode' in fields and any(k in fields for k in ['season_code', 'episode_code']):
        raise ValueError('Birleşik sezon/bölüm veya ayrı sezon ve bölüm alanlarını seçin')
    sep = profile['separator']
    if sep not in ['.', ' ', ' - ', '_']:
        raise ValueError('Geçersiz ayırıcı')
    values['codec'] = sep.join(codec_label(values.get('codec','')).split())
    active = [(k,str(values.get(k, '')).strip()) for k in fields if str(values.get(k, '')).strip()]
    parts = [value for key,value in active]
    if not parts:
        raise ValueError('Seçilen alanların hiçbirinde bilgi yok')
    if sep in ['.', '_']:
        parts = [part.replace(' ', sep) for part in parts]
    publisher_sep=profile.get('group_separator','-')
    if publisher_sep not in ['-','.','Bileşen ayırıcısı']:raise ValueError('Geçersiz yayıncı ayırıcısı')
    filename=parts[0]
    for (key,_),part in zip(active[1:],parts[1:]):
        joiner=publisher_sep if key=='group' and publisher_sep!='Bileşen ayırıcısı' else sep
        filename+=joiner+part
    filename = component(filename + path.suffix)
    folder = profile['folder']
    if folder not in FOLDERS:
        raise ValueError('Geçersiz klasör profili')

    def folder_enabled(key, default):
        value = profile.get(key, default)
        if not isinstance(value, bool):
            raise ValueError('Geçersiz klasör katmanı: ' + key)
        return value

    parent = path.parent
    if folder in FOLDER_PRESETS or folder == 'Özel şablon':
        if kind != 'Dizi':
            raise ValueError('Film için klasörleme yok seçin')
        templates = FOLDER_PRESETS.get(folder, (profile.get('root_template', ''), profile.get('season_template', '')))
        include_series = folder_enabled('include_series_folder', bool(templates[0]))
        include_season = folder_enabled('include_season_folder', bool(templates[1]))
        if folder == SINGLE_FOLDER:
            include_season = False
        season_template = profile.get('special_template', '') if folder != SINGLE_FOLDER and int(data['season']) == 0 else ''
        templates = (templates[0], season_template or templates[1])
        if not include_series:
            templates = ('', templates[1])
        if not include_season:
            templates = (templates[0], '')
        if folder == 'Özel şablon' and (include_series or include_season) and not any(templates):
            raise ValueError('En az bir klasör şablonu girin')
        folder_values = dict(data, season=f"S{int(data['season']):02}", season_number=f"{int(data['season']):02}")
        if folder == SINGLE_FOLDER and include_series:
            single_year=str(data.get('start_year') or data.get('year') or '').strip()
            if not re.fullmatch(r'\d{4}',single_year):raise ValueError('Dizi yılı gerekli; Dizi / sezon bilgisi bölümünden girin.')
            folder_values['year']=single_year
        if any('{series_years}' in t for t in templates):
            folder_values['series_years'] = year_range(data['start_year'], data['end_year'], 'Dizi')
        if any('{season_years}' in t for t in templates):
            folder_values['season_years'] = year_range(data['season_first'], data['season_last'], 'Sezon')
        for template in templates:
            rendered = render_folder(template, folder_values)
            if rendered:
                parent /= rendered
        return parent / filename
    if folder != 'Klasörleme yok':
        if kind != 'Dizi':
            raise ValueError('Film için klasörleme yok seçin')
        include_series = folder_enabled('include_series_folder', folder in ['Yalnız dizi', 'Dizi ve sezon'])
        include_season = folder_enabled('include_season_folder', folder in ['Yalnız sezon', 'Dizi ve sezon'])
        if include_series:
            parent /= component(f"{data['title']} ({year_range(data['start_year'], data['end_year'], 'Dizi')})")
        if include_season:
            parent /= component(f"{data['title']} S{int(data['season']):02} ({year_range(data['season_first'], data['season_last'], 'Sezon')})")
    return parent / filename

def key(path):
    return str(path.resolve()).casefold()

def validate(jobs):
    counts = Counter(key(t) for s, t in jobs)
    errors = []
    for source, target in jobs:
        if not source.is_file():
            errors.append(f'Kaynak bulunamadı: {source}')
        if counts[key(target)] > 1:
            errors.append(f'Aynı hedef birden fazla seçildi: {target}')
        if target.exists() and source != target:
            errors.append(f'Hedef mevcut: {target}')
        parent = target.parent
        while not parent.exists() and parent != parent.parent:
            parent = parent.parent
        if not parent.is_dir():
            errors.append(f'Hedef klasör yolu engelli: {target.parent}')
        if len(str(target.resolve())) > 250:
            errors.append(f'Windows için yol çok uzun: {target}')
    return errors

def file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()

def move_file(source, target):
    source = Path(source)
    target = Path(target)
    try:
        source.rename(target)
        return
    except OSError as exc:
        if exc.errno != errno.EXDEV and getattr(exc, 'winerror', None) not in {17, 18}:
            raise

    if target.exists():
        raise FileExistsError(str(target))
    temporary = target.with_name('.' + target.name + '.' + uuid.uuid4().hex + '.mediastmp')
    before = source.stat()
    copied = hashlib.sha256()
    try:
        with source.open('rb') as reader, temporary.open('xb') as writer:
            for chunk in iter(lambda: reader.read(4 * 1024 * 1024), b''):
                writer.write(chunk)
                copied.update(chunk)
            writer.flush()
            os.fsync(writer.fileno())
        shutil.copystat(source, temporary)
        expected = copied.hexdigest()
        if file_digest(temporary) != expected:
            raise OSError('Hedef kopyanın SHA-256 doğrulaması başarısız.')
        after = source.stat()
        if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise OSError('Kaynak dosya kopyalama sırasında değişti; kaynak korunuyor.')
        if file_digest(source) != expected:
            raise OSError('Kaynak dosya kopyalama sırasında değişti; kaynak korunuyor.')
        os.rename(temporary, target)
        try:
            source.unlink()
        except Exception:
            if file_digest(target) == expected:
                target.unlink()
            raise
    finally:
        if temporary.exists():
            temporary.unlink()

def execute(jobs, journal_dir, cancel=None, progress=None):
    errors = validate(jobs)
    if errors:
        raise ValueError('\n'.join(errors))
    journal_dir.mkdir(parents=True, exist_ok=True)
    journal = journal_dir / ('MediAsist_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.jsonl')
    completed = []
    fingerprints={}
    with journal.open('x', encoding='utf-8') as log:
        def record(state, source, target):
            log.write(json.dumps(dict(state=state, source=str(source), target=str(target),sha256=fingerprints.get(str(source),'')), ensure_ascii=False) + '\n')
            log.flush()
            os.fsync(log.fileno())
        try:
            for index, (source, target) in enumerate(jobs, 1):
                from GuvenliDosya import check_cancel
                check_cancel(cancel)
                if progress: progress(f'Dosya {index}/{len(jobs)}: {source.name}')
                if source == target:
                    continue
                if target.exists():
                    raise FileExistsError(str(target))
                fingerprints[str(source)]=file_digest(source)
                record('planned', source, target)
                target.parent.mkdir(parents=True, exist_ok=True)
                if os.name != 'nt':
                    raise OSError('Dosya uygulaması yalnız Windows için doğrulandı')
                move_file(source, target)
                completed.append((source, target))
                record('done', source, target)
        except Exception:
            for source, target in reversed(completed):
                try:
                    if source.exists():
                        raise FileExistsError(str(source))
                    if file_digest(target)!=fingerprints[str(source)]:
                        raise ValueError('Hedef dosya değişmiş; güvenli geri alma durduruldu.')
                    move_file(target, source)
                    record('rolled_back', source, target)
                except Exception as exc:
                    try: record('rollback_failed: ' + str(exc), source, target)
                    except Exception: pass
            raise
    return journal

def save_profiles(path, profiles):
    path.parent.mkdir(parents=True, exist_ok=True)
    from GuvenliDosya import atomic_write
    atomic_write(path,json.dumps(profiles,ensure_ascii=False,indent=2).encode('utf8'))
