"""Editable, pronunciation-aware Turkish recap captions for episode subtitles."""
import re
from pathlib import Path
from DiziAdlari import normalized_name

# These suffixes refer to a title's spoken ending, not its last letter.
PRONUNCIATION_SUFFIXES = {
    "Breaking Bad": "de",
    "Supernatural": "de",
    "Game of Thrones": "ta",
    "The Walking Dead": "de",
    "Friends": "te",
    "Lost": "ta",
}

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
GENITIVE_BY_LOCATIVE = {"da":"ın","de":"in","ta":"ın","te":"in","nda":"nın","nde":"nin"}
# English pronunciation does not always determine genitive from the locative.
GENITIVE_OVERRIDES = {"Breaking Bad":"in","Supernatural":"ın","Game of Thrones":"un","The Walking Dead":"in","Friends":"in","Lost":"un"}

def recap_caption(path, suffix=None, template="X'te daha önce..."):
    title=series_name(path)
    if title is None:
        raise ValueError("Bölüm adından dizi adı belirlenemedi. Kalıbı elle yazın.")
    if suffix is None:
        lookup={normalized_name(k):v for k,v in PRONUNCIATION_SUFFIXES.items()}
        suffix=lookup.get(normalized_name(title))
    if suffix not in GENITIVE_BY_LOCATIVE:
        raise ValueError("Dizinin telaffuzu bilinmiyor. Türkçe eki elle seçin.")
    kind=TEMPLATES.get(template)
    if not kind:
        raise ValueError("Önceki bölüm kalıbı tanınmadı.")
    loc=title+"'"+suffix
    genitive={normalized_name(k):v for k,v in GENITIVE_OVERRIDES.items()}.get(normalized_name(title),GENITIVE_BY_LOCATIVE[suffix])
    gen=title+"'"+genitive
    options={
        "locative_previous":loc+" daha önce...",
        "genitive_episodes":gen+" önceki bölümlerinde...",
        "genitive_episode":gen+" önceki bölümünde...",
        "genitive_season":gen+" önceki sezonunda...",
        "locative_last_season":loc+" geçen sezon...",
        "locative_last_episode":loc+" geçen bölüm...",
        "locative_so_far":loc+" şimdiye kadar...",
        "genitive_story":gen+" hikâyesinde şimdiye kadar...",
    }
    return "<i>"+options[kind]+"</i>"
