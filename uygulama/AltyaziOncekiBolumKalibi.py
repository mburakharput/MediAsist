"""Generate an editable recap subtitle from a series episode filename."""
import re
from pathlib import Path

def series_name(path):
    stem = Path(path).stem
    episode = re.search(r"(?i)(?:^|[ ._-])S[0-9]{1,2}[ ._-]*E[0-9]{1,3}(?=$|[ ._-])", stem)
    if not episode:
        return None
    title = re.sub(r"[._]+", " ", stem[:episode.start()]).strip(" -")
    return title if 1 <= len(title) <= 80 else None

def recap_caption(path, suffix="te"):
    title=series_name(path)
    if title is None:
        raise ValueError("Bölüm dosyasında S01E01 benzeri bölüm işareti bulunamadı.")
    if suffix not in ("da", "de", "ta", "te", "nda", "nde"):
        raise ValueError("Dizi adı eki geçersiz.")
    return "<i>" + title + "'" + suffix + " daha önce...</i>"
