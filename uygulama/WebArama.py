"""Ücretsiz web araması ve kullanıcının seçtiği adı güvenli önizleme."""
import re
from pathlib import Path
from urllib.parse import urlencode
from KolayAdlandirici import EPISODE, analyze, safe_title


def identify(path):
    path = Path(path)
    episode = EPISODE.match(path.stem)
    if episode:
        title, season, number, _ = episode.groups()
        query = re.sub(r'[._]+',' ',title).strip()
        return {'kind':'tv','query':query,'season':int(season),'episode':int(number)}
    movie = re.fullmatch(r'(.+?)[. _-]+\(?((?:19|20)\d{2})\)?(.*)',path.stem)
    if not movie:
        raise ValueError('Film adını güvenle ayırmak için dosyada yapım yılı bulunmalı (örnek: Film.Adi.2024.1080p.mkv).')
    title, year, rest = movie.groups()
    if rest and rest[0] not in '. _-':
        raise ValueError('Film yılı güvenle ayrılamadı.')
    return {'kind':'movie','query':re.sub(r'[._]+',' ',title).strip()+' '+year,
            'year':year,'rest':rest}


def search_url(provider, query):
    query = query.strip()
    if not query:
        raise ValueError('Arama adı boş olamaz.')
    if provider == 'TMDB':
        return 'https://www.themoviedb.org/search?' + urlencode({'query':query})
    if provider == 'IMDb':
        return 'https://www.imdb.com/find/?' + urlencode({'q':query,'s':'tt'})
    raise ValueError('Desteklenmeyen arama sitesi.')


def preview(path, selected_title):
    path = Path(path)
    info = identify(path)
    title = safe_title(selected_title.strip())
    if not title or title in ('.','..'):
        raise ValueError('Geçerli bir ad girin.')
    if info['kind'] == 'tv':
        return analyze(path,episode_name=selected_title)
    # Preserve the release year, technical fields and source tag verbatim.
    filename = title + '.' + info['year'] + info['rest'] + path.suffix
    source = re.search(r'-([A-Za-z0-9][A-Za-z0-9.]*)$',info['rest'])
    return (source.group(1) if source else ''), filename
