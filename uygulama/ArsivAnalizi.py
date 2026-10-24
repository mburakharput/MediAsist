"""Fast local library inventory with cached TVmaze and optional OMDb metadata."""
import json
import os
import re
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from AltyaziEsleme import VIDEO
from Profiller import metadata
from Yollar import ANA_KLASOR

OMDB_KEY_FILE = ANA_KLASOR / 'Ayarlar' / 'omdb.dpapi'
CACHE_FILE = ANA_KLASOR / 'Ayarlar' / 'arsiv_analiz.json'
CACHE_TTL = 14 * 24 * 60 * 60


def _normalized(value):
    return re.sub(r'[^\w]', '', str(value).casefold())


def _name_data(path, kind):
    path = Path(path)
    parser_path = path.parent / '__MediAsist_name_only__' / (path.stem + '.srt')
    return metadata(parser_path, kind)


def scan_local(root, cancel=None, progress=None):
    root = Path(root).resolve()
    groups = {}
    video_count = 0
    warnings = []
    cancelled = lambda: cancel is not None and cancel.is_set()
    for current, directories, names in os.walk(root, followlinks=False):
        if cancelled():
            break
        parent = Path(current)
        directories[:] = [name for name in directories if not (parent / name).is_symlink() and
                          not (hasattr(parent / name, 'is_junction') and (parent / name).is_junction())]
        if progress:
            progress('Yerel arşiv taranıyor: ' + str(parent))
        for name in names:
            if cancelled():
                break
            path = parent / name
            if path.is_symlink() or path.suffix.lower() not in VIDEO:
                continue
            video_count += 1
            try:
                episode_data = _name_data(path, 'Dizi')
                is_episode = bool(episode_data.get('number'))
                data = episode_data if is_episode else _name_data(path, 'Film')
            except (ValueError,OSError) as exc:
                warnings.append(str(path)+': '+str(exc));continue
            title = data.get('title') or path.stem
            year = str(data.get('year') or '')
            kind = 'Dizi' if is_episode else 'Film'
            key = '|'.join((kind, _normalized(title), year))
            group = groups.setdefault(key, dict(key=key, kind=kind, title=title, year=year,
                                                files=0, size=0, episodes=set(), sample_release=name))
            group['files'] += 1
            try:
                group['size'] += path.stat().st_size
            except OSError:
                pass
            if is_episode:
                season = int(episode_data.get('season') or 1)
                first = int(episode_data['number'])
                last = int(episode_data.get('number_last') or first)
                group['episodes'].update((season, number) for number in range(first, last + 1))
    return dict(groups=list(groups.values()), video_count=video_count, cancelled=cancelled(), warnings=warnings)


def _request_json(url):
    request = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'MediAsist/1.0'})
    try:
        with urlopen(request, timeout=18) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code == 429:
            raise RuntimeError('Servis hız sınırı uyguladı; önbellek korunuyor, daha sonra yenileyin.') from exc
        raise RuntimeError(f'HTTP {exc.code}') from exc
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError('İnternet servisine erişilemedi: ' + str(exc)) from exc


def _tvmaze_record(title, year, show_id=None):
    if show_id is None:
        from DiziAdlari import search
        exact = search(title,_request_json)
        if year:
            dated = [show for show in exact if str(show.get('premiered') or '')[:4] == year]
            if dated:
                exact = dated
            elif exact:
                return dict(match_status='Eşleşme gerekli', episodes=[], candidates=exact)
        if len(exact) != 1:
            return dict(match_status='Eşleşme gerekli' if exact else 'TVmaze eşleşmesi yok', episodes=[], candidates=exact)
        show = exact[0]
    else:
        show = _request_json(f'https://api.tvmaze.com/shows/{int(show_id)}')
    episode_url = f"https://api.tvmaze.com/shows/{int(show['id'])}/episodes?specials=1"
    episodes = _request_json(episode_url)
    country = ((show.get('network') or {}).get('country') or
               (show.get('webChannel') or {}).get('country') or {}).get('name', '')
    return dict(match_status='Eşleşti', show_id=show.get('id'), imdb_id=(show.get('externals') or {}).get('imdb'),
                matched_title=show.get('name') or title, premiered=show.get('premiered') or '',
                country=country, genres=show.get('genres') or [],
                tvmaze_rating=(show.get('rating') or {}).get('average'),
                episodes=[dict(season=int(item['season']), number=int(item['number']),
                               airdate=item.get('airdate') or '')
                          for item in episodes if item.get('season') is not None and item.get('number') is not None])


def _omdb_record(group, record, api_key):
    params = {'apikey': api_key}
    imdb_id = record.get('imdb_id')
    if imdb_id:
        params['i'] = imdb_id
    else:
        params['t'] = group['title']
        if group['year']:
            params['y'] = group['year']
        params['type'] = 'series' if group['kind'] == 'Dizi' else 'movie'
    result = _request_json('https://www.omdbapi.com/?' + urlencode(params))
    if result.get('Response') != 'True':
        return dict(imdb_status=result.get('Error') or 'IMDb kaydı bulunamadı')
    rating = result.get('imdbRating')
    valid_rating = rating if rating and rating != 'N/A' and re.fullmatch(r'\d+(?:\.\d+)?', str(rating)) else ''
    return dict(imdb_status='Hazır' if valid_rating else 'Puan yok', imdb_rating=valid_rating,
                imdb_votes=result.get('imdbVotes') if result.get('imdbVotes') != 'N/A' else '')


def _load_cache(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf8'))
        if isinstance(data,dict) and data.get('version') == 1 and isinstance(data.get('records'), dict):
            valid={}
            for key,entry in data['records'].items():
                if not isinstance(entry,dict):continue
                if any(field in entry and not isinstance(entry[field],dict) for field in ('tvmaze','imdb')):continue
                try:
                    for field in ('tvmaze_at','imdb_at'):float(entry.get(field) or 0)
                except (ValueError,TypeError):continue
                if not isinstance(entry.get('tvmaze',{}).get('episodes',[]),list):continue
                valid[key]=entry
            return valid
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _save_cache(path, records):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    from GuvenliDosya import atomic_write
    atomic_write(path,json.dumps(dict(version=1,records=records),ensure_ascii=False).encode('utf8'))


def select_show(cache_path, key, show_id):
    records = _load_cache(cache_path)
    entry = records.setdefault(key, {})
    entry['selected_show_id'] = int(show_id)
    entry['tvmaze_at'] = 0
    _save_cache(cache_path, records)


def analyze_archive(root, cache_path=None, omdb_key='', cancel=None, progress=None, refresh=False):
    cache_path = Path(cache_path or CACHE_FILE)
    records = _load_cache(cache_path)
    inventory = scan_local(root, cancel, progress)
    rows = [];warnings=list(inventory.get('warnings',[]))
    now = time.time()
    omdb_error = ''
    for index, group in enumerate(inventory['groups'], 1):
        if cancel is not None and cancel.is_set():
            break
        if progress:
            progress(f"Çevrimiçi bilgiler: {group['title']} ({index}/{len(inventory['groups'])})")
        entry = records.get(group['key'], {})
        record = entry.get('tvmaze', {})
        fetched_at = float(entry.get('tvmaze_at') or 0)
        if group['kind'] == 'Dizi' and (refresh or now - fetched_at > CACHE_TTL or (entry.get('lookup_version',0)<2 and record.get('match_status')!='Eşleşti')):
            try:
                record = _tvmaze_record(group['title'], group['year'], entry.get('selected_show_id'))
                records[group['key']] = dict(entry, tvmaze=record, tvmaze_at=now, lookup_version=2)
                entry = records[group['key']]
                _save_cache(cache_path, records)
            except RuntimeError as exc:
                warning=str(exc);warnings.append(group['title']+': '+warning)
                record = dict(record, cache_warning=warning)
                if not record.get('episodes'):
                    record['match_status']='Çevrimiçi bilgi alınamadı'
        elif group['kind'] != 'Dizi':
            record = dict(match_status='Film')

        imdb = entry.get('imdb', {})
        imdb_at = float(entry.get('imdb_at') or 0)
        if omdb_key and not omdb_error and (refresh or now - imdb_at > CACHE_TTL):
            try:
                imdb = _omdb_record(group, record, omdb_key)
                records[group['key']] = dict(entry, imdb=imdb, imdb_at=now)
                entry = records[group['key']]
                _save_cache(cache_path, records)
            except RuntimeError as exc:
                omdb_error = str(exc)
                warnings.append('OMDb: '+omdb_error)
                if not imdb.get('imdb_rating'):
                    imdb = dict(imdb_status=omdb_error)
        elif not omdb_key:
            imdb = dict(imdb_status='OMDb anahtarı gerekli')

        expected = set()
        if group['kind'] == 'Dizi' and record.get('match_status') == 'Eşleşti':
            for episode in record.get('episodes', []):
                airdate = episode.get('airdate')
                if airdate and airdate <= date.today().isoformat():
                    expected.add((episode['season'], episode['number']))
        missing = sorted(expected - group['episodes'])
        if group['kind'] == 'Film':
            completeness = '—'
        elif record.get('match_status') != 'Eşleşti':
            completeness = record.get('match_status') or 'Çevrimiçi bilgi yok'
        elif expected:
            completeness = f'{len(expected) - len(missing)}/{len(expected)} bölüm'
        else:
            completeness = 'Yayınlanmış bölüm verisi yok'
        seasons = sorted({season for season, _ in group['episodes']})
        missing_text = ', '.join(f'S{season:02}E{number:02}' for season, number in missing)
        rows.append(dict(key=group['key'],kind=group['kind'], title=group['title'], year=group['year'],
                         country=record.get('country') or '', imdb_rating=imdb.get('imdb_rating') or '',
                         imdb_votes=imdb.get('imdb_votes') or '', imdb_status=imdb.get('imdb_status') or '',
                         match_status=record.get('match_status') or 'Eşleşme yok',
                         seasons=seasons, episode_count=len(group['episodes']), completeness=completeness,
                         missing=missing, missing_text=missing_text, files=group['files'], size=group['size'],
                         sample_release=group.get('sample_release',''),show_id=record.get('show_id'),matched_title=record.get('matched_title') or group['title'],
                         genres=record.get('genres') or [],candidates=record.get('candidates') or [],
                         warning=record.get('cache_warning') or ''))
    return dict(rows=sorted(rows, key=lambda row: (row['kind'], row['title'].casefold(), row['year'])),
                video_count=inventory['video_count'], cancelled=inventory['cancelled'] or
                (cancel is not None and cancel.is_set()), imdb_error=omdb_error,
                warnings=warnings,cache_path=str(cache_path))