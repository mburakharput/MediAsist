"""Mevcut altyazı denetimlerinden salt okunur ortak kalite kayıtları.

Yeni bir kurallar motoru değildir; AltyaziMotoru.issues ve
AltyaziCakisma.suggest sonuçlarını dönüştürür. Kaynak dosyaya dokunmaz.
"""
from dataclasses import dataclass
from copy import deepcopy
import re
from AltyaziMotoru import issues
from AltyaziCakisma import suggest

ONEM = {"Zaman çakışması": "Yüksek", "Sıra dışı zaman": "Yüksek",
        "Hızlı okuma": "Orta", "Uzun satır": "Orta", "Tekrarlanan metin": "Düşük",
        "Çok kısa gösterim": "Orta", "Yetersiz boşluk": "Düşük",
        "Biçimlendirme etiketi": "Orta"}


@dataclass(frozen=True)
class KaliteBulgusu:
    tur: str
    baslangic_ms: int
    bitis_ms: int
    aciklama: str
    hedef_satirlari: tuple[int, ...]
    onem: str



# These are supplementary diagnostics only: the existing issues()/suggest()
# algorithms remain the sole authority for overlap, CPS and long-line checks.
_MIN_DURATION_MS = 500
_MIN_GAP_MS = 80
_MARKUP = re.compile(r"</?(?:i|b|u|font)\b[^>]*>", re.IGNORECASE)
_TAG = re.compile(r"^<(/?)(i|b|u|font)\b[^>]*>$", re.IGNORECASE)


def _formatting_warning(text):
    """Detect unmatched common SRT formatting tags, ignoring other markup."""
    stack = []
    for token in _MARKUP.findall(text):
        m = _TAG.fullmatch(token)
        if m is None:
            continue
        closing, tag = m.group(1), m.group(2).lower()
        if closing:
            if not stack or stack[-1] != tag:
                return True
            stack.pop()
        else:
            stack.append(tag)
    return bool(stack)


def _additional_warnings(cues):
    for i, cue in enumerate(cues):
        if cue['end'] - cue['start'] < _MIN_DURATION_MS:
            yield i, 'Çok kısa gösterim', (
                'Altyazı 500 ms altında görünüyor; izleyerek okunabilirliğini kontrol edin.')
        if _formatting_warning(cue['text']):
            yield i, 'Biçimlendirme etiketi', (
                'Açılan/kapanan i, b, u veya font etiketi eşleşmiyor; metni inceleyin.')
        if i:
            preceding = cues[i - 1]
            gap = cue['start'] - preceding['end']
            if 0 <= gap < _MIN_GAP_MS:
                yield i, 'Yetersiz boşluk', (
                    'Önceki altyazıyla aradaki boşluk 80 ms altında; oynatımda inceleyin.')


def kalite_bulgulari(cues):
    """Açık editörün zaman/metin verisini kopyalayarak yalnız öneri üret."""
    snapshot = deepcopy(cues)
    if not isinstance(snapshot, list):
        raise ValueError('Altyazı satırları liste olmalı.')
    for cue in snapshot:
        if not isinstance(cue, dict) or type(cue.get('start')) is not int or type(cue.get('end')) is not int \
           or cue['start'] < 0 or cue['end'] <= cue['start'] or not isinstance(cue.get('text'), str):
            raise ValueError('Geçersiz altyazı satırı; kalite analizi yapılmadı.')
    warnings = issues(snapshot)
    # Öneri üretimi başarısız olsa bile mevcut uyarıları gizleme.
    proposal = None
    try:
        after, _remaining = suggest(snapshot)
        proposal = after
    except ValueError:
        pass
    result = []
    for i in sorted(warnings):
        cue = snapshot[i]
        for kind in dict.fromkeys(warnings[i]):
            explanation = kind + ' — satırı videoyla karşılaştırarak inceleyin.'
            if kind == 'Zaman çakışması' and proposal and proposal[i] != cue:
                explanation += ' Güvenli çakışma aracı bu satır için zaman önerisi üretebiliyor; uygulama onay gerektirir.'
            result.append(KaliteBulgusu(kind, cue['start'], cue['end'], explanation,
                                        (i,), ONEM.get(kind, 'Bilgi')))
    for i, kind, explanation in _additional_warnings(snapshot):
        cue = snapshot[i]
        result.append(KaliteBulgusu(kind, cue['start'], cue['end'],
                                    explanation, (i,), ONEM[kind]))
    return result
