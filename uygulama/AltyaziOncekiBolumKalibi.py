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

def recap_caption(path, suffix=None):
    title=series_name(path)
    if title is None:
        raise ValueError("Bölüm adından dizi adı belirlenemedi. Kalıbı elle yazın.")
    if suffix is None:
        lookup={normalized_name(k):v for k,v in PRONUNCIATION_SUFFIXES.items()}
        suffix=lookup.get(normalized_name(title))
    if suffix not in ("da","de","ta","te","nda","nde"):
        raise ValueError("Bu dizinin okunuşu sözlükte yok. Türkçe eki seçerek kalıbı tamamlayın.")
    return "<i>"+title+"'"+suffix+" daha önce...</i>"
