"""Salt okunur, zaman tabanlı iki altyazı karşılaştırması.

Kaynak ve hedef dillerinin aynı olduğu varsayılmaz; metin benzerliği ölçülmez.
Offset ve ölçek önerileri kullanıcı onayı olmadan uygulanmaz.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from heapq import heappush, heappop
from typing import Sequence


@dataclass(frozen=True)
class Eslesme:
    kaynak: tuple[int, ...]  # 0 tabanlı SRT satır indisleri
    hedef: tuple[int, ...]
    durum: str               # eslesti | kaynak_eksik | hedef_fazla | belirsiz
    guven: str               # yuksek | orta | dusuk | yok
    baslangic_ms: int
    bitis_ms: int

    def as_dict(self) -> dict:
        return {
            'kaynak_satirlari': [i + 1 for i in self.kaynak],
            'hedef_satirlari': [i + 1 for i in self.hedef],
            'durum': self.durum,
            'guven': self.guven,
            'baslangic_ms': self.baslangic_ms,
            'bitis_ms': self.bitis_ms,
        }


def _check(cues: Sequence[dict]) -> None:
    previous = -1
    for cue in cues:
        if (not isinstance(cue, dict) or
                type(cue.get('start')) is not int or
                type(cue.get('end')) is not int or
                cue['start'] < 0 or cue['end'] <= cue['start'] or
                cue['start'] < previous):
            raise ValueError('Geçersiz veya sırasız altyazı zamanları.')
        previous = cue['start']


def karsilastir(kaynak: Sequence[dict], hedef: Sequence[dict], *,
                kayma_ms: int = 0, olcek: float = 1.0,
                esik: float = .35, azami_grup: int = 4,
                manuel_noktalar: Sequence[tuple[int, int]] = ()) -> list[Eslesme]:
    """Hedef altyazı zamanlarını kaynak eksenine dönüştürerek eşleştir.

    Olcek ve kayma: hedef_zaman * olcek + kayma_ms.
    Eşleşme yeterli süre örtüşmesine dayanır; kısa bir temas eşleşme değildir.
    Karmaşık çoktan-çoğa kümeler belirsizdir ve otomatik düzenlenemez.
    """
    _check(kaynak)
    _check(hedef)
    # Explicit pairings take precedence over temporal overlap, but may not
    # produce crossed or duplicated anchors. Indices are zero-based.
    anchors = tuple(manuel_noktalar)
    if any(not isinstance(pair, (tuple, list)) or len(pair) != 2 or
           type(pair[0]) is not int or type(pair[1]) is not int or
           not (0 <= pair[0] < len(kaynak)) or not (0 <= pair[1] < len(hedef))
           for pair in anchors):
        raise ValueError('Manuel eşleştirme noktası geçersiz.')
    anchors = tuple(sorted(anchors))
    if any(a[0] >= b[0] or a[1] >= b[1]
           for a, b in zip(anchors, anchors[1:])):
        raise ValueError('Manuel eşleştirmeler tekrar edemez veya çaprazlanamaz.')
    if anchors:
        # Separate independent sections at each approved anchor. No automatic
        # edge can consume the manually paired source or target row.
        output = []
        prev_a, prev_b = -1, -1
        for i, j in anchors:
            segment = karsilastir(kaynak[prev_a + 1:i], hedef[prev_b + 1:j],
                                  kayma_ms=kayma_ms, olcek=olcek, esik=esik,
                                  azami_grup=azami_grup)
            for item in segment:
                output.append(Eslesme(tuple(k + prev_a + 1 for k in item.kaynak),
                                      tuple(k + prev_b + 1 for k in item.hedef),
                                      item.durum, item.guven, item.baslangic_ms, item.bitis_ms))
            t, u = round(hedef[j]['start'] * olcek + kayma_ms), round(hedef[j]['end'] * olcek + kayma_ms)
            output.append(Eslesme((i,), (j,), 'eslesti', 'orta',
                                  min(kaynak[i]['start'], t), max(kaynak[i]['end'], u)))
            prev_a, prev_b = i, j
        segment = karsilastir(kaynak[prev_a + 1:], hedef[prev_b + 1:],
                              kayma_ms=kayma_ms, olcek=olcek, esik=esik,
                              azami_grup=azami_grup)
        for item in segment:
            output.append(Eslesme(tuple(k + prev_a + 1 for k in item.kaynak),
                                  tuple(k + prev_b + 1 for k in item.hedef),
                                  item.durum, item.guven, item.baslangic_ms, item.bitis_ms))
        return sorted(output, key=lambda x: (x.baslangic_ms, x.bitis_ms))
    if (type(kayma_ms) is not int or not isfinite(olcek) or
            not .8 <= olcek <= 1.2 or not 0 < esik <= 1 or
            type(azami_grup) is not int or azami_grup < 1):
        raise ValueError('Karşılaştırma parametreleri geçersiz.')
    a = [(c['start'], c['end']) for c in kaynak]
    b = [(round(c['start'] * olcek + kayma_ms),
          round(c['end'] * olcek + kayma_ms)) for c in hedef]
    edges = [set() for _ in a]
    reverse = [set() for _ in b]
    # Sweep by start time, retaining only active intervals of the other
    # subtitle. Typical episode files are near-linear rather than O(N*M).
    events = sorted([(s, 0, i, e) for i, (s, e) in enumerate(a)] +
                    [(s, 1, j, e) for j, (s, e) in enumerate(b)])
    active = [dict(), dict()]
    expiry = [[], []]
    for start, side, index, end in events:
        for k in (0, 1):
            while expiry[k] and expiry[k][0][0] <= start:
                expiration, expired = heappop(expiry[k])
                active[k].pop(expired, None)
        for other, other_end in active[1 - side].items():
            intersection = min(end, other_end) - start
            shorter = min(end - start, other_end - (b[other][0] if side == 0 else a[other][0]))
            if shorter > 0 and intersection > 0 and intersection / shorter >= esik:
                i, j = (index, other) if side == 0 else (other, index)
                edges[i].add(j)
                reverse[j].add(i)
        active[side][index] = end
        heappush(expiry[side], (end, index))
    seen_a: set[int] = set()
    seen_b: set[int] = set()
    groups: list[Eslesme] = []

    def add_component(first: int) -> None:
        pending = [('a', first)]
        aa: set[int] = set()
        bb: set[int] = set()
        while pending:
            side, index = pending.pop()
            if side == 'a':
                if index in aa:
                    continue
                aa.add(index)
                pending.extend(('b', j) for j in edges[index])
            else:
                if index in bb:
                    continue
                bb.add(index)
                pending.extend(('a', i) for i in reverse[index])
        seen_a.update(aa)
        seen_b.update(bb)
        times = [a[i] for i in aa] + [b[j] for j in bb]
        if not bb:
            status, confidence = 'kaynak_eksik', 'yok'
        elif len(aa) > azami_grup or len(bb) > azami_grup or (len(aa) > 1 and len(bb) > 1):
            status, confidence = 'belirsiz', 'dusuk'
        else:
            # The fraction of the union covered by overlapping speech windows
            # is a conservative indicator, not a translation accuracy estimate.
            covered = sum(max(0, min(a[i][1], b[j][1]) - max(a[i][0], b[j][0]))
                          for i in aa for j in bb)
            duration = max(e for _, e in times) - min(s for s, _ in times)
            ratio = min(1.0, covered / max(1, duration))
            confidence = 'yuksek' if ratio >= .7 else 'orta' if ratio >= .4 else 'dusuk'
            status = 'eslesti' if ratio >= .4 else 'belirsiz'
        groups.append(Eslesme(tuple(sorted(aa)), tuple(sorted(bb)), status,
                              confidence, min(s for s, _ in times),
                              max(e for _, e in times)))

    for i in range(len(a)):
        if i not in seen_a:
            add_component(i)
    for j, (s, e) in enumerate(b):
        if j not in seen_b:
            groups.append(Eslesme((), (j,), 'hedef_fazla', 'yok', s, e))
    groups.sort(key=lambda x: (x.baslangic_ms, x.bitis_ms,
                                x.kaynak if x.kaynak else (len(a),)))
    return groups
