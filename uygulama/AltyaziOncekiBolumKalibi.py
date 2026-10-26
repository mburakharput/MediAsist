"""Editable, pronunciation-aware Turkish recap captions for episode subtitles."""
import re
from pathlib import Path
from DiziAdlari import normalized_name

def series_name(path):
    stem=Path(path).stem
    episode=re.search(r"(?i)(?:^|[ ._-])S[0-9]{1,2}[ ._-]*E[0-9]{1,3}(?=$|[ ._-])",stem)
    if not episode:
        return None
    title=re.sub(r"[._]+"," ",stem[:episode.start()]).strip(" -")
    return title if 1 <= len(title) <= 80 else None

TEMPLATES = {
    "X'te daha önce...": "locative_previous",
    "X'in önceki bölümlerinde...": "genitive_episodes",
    "X'in önceki bölümünde...": "genitive_episode",
    "X'in önceki sezonunda...": "genitive_season",
    "X'te geçen sezon...": "locative_last_season",
    "X'te geçen bölüm...": "locative_last_episode",
    "X'te şimdiye kadar...": "locative_so_far",
    "X'in hikâyesinde şimdiye kadar...": "genitive_story",
}
LOCATIVE_SUFFIXES=("da","de","ta","te")
GENITIVE_SUFFIXES=("ın","in","un","ün","nın","nin","nun","nün")

def recap_caption(path, *, locative=None, genitive=None, template="X'te daha önce..."):
    title=series_name(path)
    if not title:
        raise ValueError("Bölüm adından dizi adı belirlenemedi.")
    kind=TEMPLATES.get(template)
    if not kind:
        raise ValueError("Önceki bölüm kalıbı tanınmadı.")
    uses_genitive=kind.startswith("genitive_")
    suffix=genitive if uses_genitive else locative
    valid=GENITIVE_SUFFIXES if uses_genitive else LOCATIVE_SUFFIXES
    if suffix not in valid:
        raise ValueError("Dizinin telaffuzuna uygun eki seçin.")
    name=title+"'"+suffix
    endings={
        "locative_previous":" daha önce...",
        "genitive_episodes":" önceki bölümlerinde...",
        "genitive_episode":" önceki bölümünde...",
        "genitive_season":" önceki sezonunda...",
        "locative_last_season":" geçen sezon...",
        "locative_last_episode":" geçen bölüm...",
        "locative_so_far":" şimdiye kadar...",
        "genitive_story":" hikâyesinde şimdiye kadar...",
    }
    return "<i>"+name+endings[kind]+"</i>"
