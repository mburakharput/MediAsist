"""Existing Turkish proofing proposals -> read-only shared-review records.

Never run proofing again, alter decisions or write subtitle files here.
"""
from dataclasses import dataclass
from AltyaziMotoru import millis


@dataclass(frozen=True)
class YazimBulgusu:
    baslangic_ms: int
    bitis_ms: int
    aciklama: str
    hedef_satirlari: tuple[int, ...]
    onem: str = 'İnceleme'


def yazim_bulgulari(review):
    """Use the *existing* Review proposal/decision state; no SRT mutation."""
    if review is None:
        return []
    result = []
    for p in review.proposals:
        # Review's existing acceptance rules are authoritative. Automatically
        # applied replacements are not pending user review.
        if p.decision == 'Otomatik' or not review.requires_review(p):
            continue
        if not 0 <= p.cue < len(review.cues):
            continue
        cue = review.cues[p.cue]
        try:
            a, b = cue.time.split('-->', 1)
            first = millis(a)
            last = millis(b.split()[0])
        except (ValueError, TypeError):
            continue
        if last <= first:
            continue
        explanation = (f'{p.category}: {p.phrase} · Karar: {p.decision}. '
                       'Düzeltme ve onay yalnız Türkçe denetimi ekranında yapılır.')
        result.append(YazimBulgusu(first,last,explanation,(p.cue,)))
    return result
