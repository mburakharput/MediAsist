"""Editable, pronunciation-aware Turkish recap captions for episode subtitles."""
import re
from pathlib import Path
from DiziAdlari import normalized_name

def series_name(path):
    stem=Path(path).stem
    episode=re.search(r"(?i)(?:^|[ ._-])S[0-9]{1,2}[ ._-]*E[0-9]{1,3}(?=$|[ ._-])",stem)
    if not episode:
        return None
    title=re.sub(r"[._-]+"," ",stem[:episode.start()]).strip(" -")
    if title.isascii() and title.islower():title=title.title()
    return title if 1 <= len(title) <= 80 else None

TEMPLATES = {
    "Otomatik (mevcut ifadeyi koru)": "locative_previous",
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

_VOWELS = "aeıioöuü"
_BACK = "aıou"
_VOICELESS = "çfhkpsşt"

# English final words frequently read differently from their spelling.
# These are pronunciation endings, not show-specific manual selections.
_PRONOUNCED_ENDINGS = {
    "home": ("o", "m"), "bad": ("e", "d"),
    "show": ("o", "v"), "way": ("e", "y"),
    "house": ("a", "s"), "time": ("a", "m"),
    "life": ("a", "f"), "world": ("ö", "d"),
    "love": ("a", "v"), "night": ("a", "t"),
}

def _turkish_suffixes(title):
    """Best-effort inflection from the series name without user-maintained lists.

    Foreign names can have non-obvious pronunciation; the output remains
    visible in the editor before it is applied.
    """
    word = re.findall(r"[A-Za-zÇĞİIÖŞÜçğıöşü]+", title)
    if not word:
        raise ValueError("Dizi adının son sözcüğünden ek üretilemedi.")
    last = word[-1].lower().replace("i̇", "i")
    vowels = [v for v in last if v in _VOWELS]
    if not vowels:
        raise ValueError("Dizi adının sesli harfi belirlenemedi.")
    vowel, final_sound = _PRONOUNCED_ENDINGS.get(last, (vowels[-1], last[-1]))
    front = vowel not in _BACK
    rounded = vowel in "oöuü"
    locative = ("t" if final_sound in _VOICELESS else "d") + ("e" if front else "a")
    gen_vowel = ("ü" if front else "u") if rounded else ("i" if front else "ı")
    genitive = ("n" if final_sound in _VOWELS else "") + gen_vowel + "n"
    return locative, genitive


def recap_caption(path, *, locative=None, genitive=None, template="X'te daha önce..."):
    title=series_name(path)
    if not title:
        raise ValueError("Bölüm adından dizi adı belirlenemedi.")
    kind=TEMPLATES.get(template)
    if not kind:
        raise ValueError("Önceki bölüm kalıbı tanınmadı.")
    uses_genitive=kind.startswith("genitive_")
    inferred_locative, inferred_genitive = _turkish_suffixes(title)
    suffix = (genitive or inferred_genitive) if uses_genitive else (locative or inferred_locative)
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
