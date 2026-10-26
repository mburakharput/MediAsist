"""Apply reviewed subtitle corrections to the already opened SRT in place."""
from pathlib import Path
from AltyaziMotoru import read_srt, save_srt_in_place

def apply_review_to_source(review):
    source=Path(review.path)
    raw,cues=read_srt(source)
    if raw!=review.raw:
        raise ValueError("Yazım incelemesinden sonra kaynak SRT değişti. İncelemeyi yeniden başlatın.")
    if len(cues)!=len(review.cues):
        raise ValueError("İnceleme ve düzenleme satır sayıları eşleşmiyor.")
    for i,(cue,old) in enumerate(zip(cues,review.cues)):
        if cue["text"]!=old.text.strip():
            raise ValueError(f"{i+1}. satır inceleme sırasında değişmiş. Yeniden denetleyin.")
        replacement=review.cue_text(i).strip()
        # A blank result is never silently written as an invalid SRT entry.
        if not replacement:
            raise ValueError(f"{i+1}. satır boş kalıyor; kaydetmeden önce düzenleyin.")
        cue["text"]=replacement
    return save_srt_in_place(source,raw,cues)
