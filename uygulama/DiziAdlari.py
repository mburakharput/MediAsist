"""Conservative show-name equivalence shared by naming, import and archive lookup."""
import re
import unicodedata
from urllib.parse import quote


def normalized_name(value):
    value=unicodedata.normalize('NFKC',str(value)).casefold().replace('ı','i')
    value=value.replace('&',' and ')
    return re.sub(r'[\W_]+','',value,flags=re.UNICODE)


# Explicit expansions only; arbitrary similar titles or initials never auto-match.
_GROUPS={
    'Law & Order: Special Victims Unit':('SVU','Law and Order SVU','Law Order SVU','LOSVU'),
    'Game of Thrones':('GOT',),
    'The Walking Dead':('TWD',),
    'How I Met Your Mother':('HIMYM',),
    'The Big Bang Theory':('TBBT',),
}
ALIASES={normalized_name(alias):title for title,aliases in _GROUPS.items() for alias in aliases}


def identity(name):
    key=normalized_name(name)
    return normalized_name(ALIASES.get(key,name))


def search_queries(name):
    raw=re.sub(r'\s+',' ',re.sub(r'[._]+',' ',str(name))).strip()
    if not raw:return []
    values=[raw]
    expanded=ALIASES.get(normalized_name(raw))
    if expanded:values.append(expanded)
    if '&' in raw:values.append(raw.replace('&',' and '))
    elif re.search(r'\band\b',raw,re.I):values.append(re.sub(r'\band\b','&',raw,flags=re.I))
    return list(dict.fromkeys(re.sub(r'\s+',' ',q).strip() for q in values))


def search(name,fetch,allow_suggestions=False):
    target=identity(name);all_shows={}
    for query in search_queries(name):
        for item in fetch('https://api.tvmaze.com/search/shows?q='+quote(query)):
            show=item.get('show') or {};show_id=show.get('id')
            if isinstance(show_id,int) and not isinstance(show_id,bool) and show_id>0 and isinstance(show.get('name'),str):
                all_shows.setdefault(show_id,show)
    matches=[show for show in all_shows.values() if identity(show['name'])==target]
    # Suggestions are displayed for explicit user choice, never passed to auto lookup.
    return matches or (list(all_shows.values()) if allow_suggestions else [])
