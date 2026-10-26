"""Preview-safe recurring recap subtitle normalization across SRT episodes."""
import re
from AltyaziMotoru import read_srt, save_srt_in_place
from AltyaziOncekiBolumKalibi import recap_caption

DEFAULT_PATTERNS = (
    r"(?:.{1,65}?\s+)?(?:da|de|ta|te)\s+daha\s+önce\.{0,3}",
    r".{1,65}?(?:nın|nin|nun|nün|ın|in|un|ün)\s+önceki\s+bölümlerinde\.{0,3}",
    r"önceki\s+bölümler(?:de|inde)\.{0,3}",
    r"daha\s+önce(?:ki\s+bölümlerde)?\.{0,3}",
)

def recap_matches(text, patterns=DEFAULT_PATTERNS):
    """Only a short, standalone recap caption is eligible, never dialogue."""
    plain=re.sub(r"<[^>]*>|\{\\an[1-9]\}","",text).strip()
    if "\n" in plain or len(plain)>110 or not plain:
        return False
    return any(re.fullmatch(pattern,plain,re.I) is not None for pattern in patterns)

def planned_changes(paths, replacement, *, first_seconds=180, auto_title=False, template="X'te daha önce...", locative=None, genitive=None):
    if not replacement.strip() or "\n" in replacement or "-->" in replacement:
        raise ValueError("Standart ifade tek satırlık geçerli bir metin olmalı.")
    if not 0 < first_seconds <= 3600:
        raise ValueError("Giriş aralığı geçersiz.")
    changes=[]
    for path in paths:
        raw,cues=read_srt(path)
        target=recap_caption(path,locative=locative,genitive=genitive,template=template) if auto_title else replacement.strip()
        hits=[]
        for i,cue in enumerate(cues):
            if cue["start"]>first_seconds*1000:
                break
            if recap_matches(cue["text"]):
                hits.append((i,cue["text"],target))
        if hits:
            changes.append((path,raw,cues,hits))
    return changes

def apply_plan(changes):
    """Each source is checked against previewed bytes before any replacement."""
    import copy
    results=[]
    # Preflight all originals before starting any changes.
    for path,raw,_cues,_hits in changes:
        if path.read_bytes()!=raw:
            raise ValueError(f"Önizlemeden sonra dosya değişmiş: {path.name}")
    for path,raw,cues,hits in changes:
        after=copy.deepcopy(cues)
        for row,_old,new in hits:
            after[row]["text"]=new
        save_srt_in_place(path,raw,after)
        results.append((path,len(hits)))
    return results
