"""İki altyazı için salt okunur, muhafazakâr sabit zaman kayması ön kontrolü.

Bu öneri çeviriyi doğrulamaz, zamanları değiştirmez veya dosya kaydetmez.
Yetersiz/çelişkili kanıtta öneri üretilmez. FPS farkı ayrı incelenmelidir.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from AltyaziKarsilastirma import karsilastir, _check


@dataclass(frozen=True)
class KaymaOnerisi:
    kayma_ms: int
    baslangicta_eslesen: int
    onerilen_eslesen: int
    aciklama: str = ('Olası sabit zaman kayması. Eksik çeviri sonucu vermeden önce '
                     'öneriyi önizleyin; farklı kurgu veya FPS farkı olabilir.')


def _say(eslesmeler):
    # Çoktan çoğa belirsizleri kesin eşleşme gibi değerlendirmeyelim.
    return sum(len(e.kaynak) for e in eslesmeler
               if e.durum == 'eslesti' and e.guven in ('yuksek', 'orta'))


def olasi_sabit_kayma(kaynak, hedef, *, olcek=1.0, mevcut_kayma_ms=0):
    """Yalnız güçlü ve tekrar eden zaman eşleşmelerinde bir kayma öner.

    İki tarafta en az dört zaman aralığı; kayma sonrası en az üç ek güçlü
    eşleşme; en az %60 kaynak kapsamı gerekir. En fazla 24 aday sınanır.
    """
    _check(kaynak)
    _check(hedef)
    # Büyük dosyalarda Qt ana iş parçacığında uzun öneri araması yapma.
    if len(kaynak) < 4 or len(hedef) < 4 or len(kaynak) > 2500 or len(hedef) > 2500:
        return None
    if not isinstance(mevcut_kayma_ms, int) or isinstance(mevcut_kayma_ms, bool):
        raise ValueError('Zaman kayması tamsayı olmalı.')
    # Önce ölçek ve diğer parametreleri mevcut motor doğrulasın.
    baseline = _say(karsilastir(kaynak, hedef, olcek=olcek, kayma_ms=mevcut_kayma_ms))
    durations = Counter()
    # Sadece aynı uzunluktaki satır aralıklarını eşleştirerek rastlantısal
    # metin veya dil benzerliği varsayımından kaçın.
    for a in kaynak[:35]:
        duration_a = a['end'] - a['start']
        for b in hedef[:35]:
            scaled = (b['end'] - b['start']) * olcek
            if abs(duration_a - scaled) > 250:
                continue
            offset = round((a['start'] - b['start'] * olcek) / 100) * 100
            if abs(offset) > 120000 or abs(offset - mevcut_kayma_ms) < 500:
                continue
            durations[offset] += 1
    # Tek tesadüfi benzerlikten öneri çıkarmayalım.
    options = sorted(((-count, abs(offset), offset) for offset, count in durations.items()
                      if count >= 3))[:24]
    best = None
    for _negative_count, _distance, offset in options:
        match_count = _say(karsilastir(kaynak, hedef, olcek=olcek, kayma_ms=offset))
        if match_count < baseline + 3 or match_count < 4 or match_count / len(kaynak) < .6:
            continue
        if best is None or (match_count, -abs(offset)) > (best[0], -abs(best[1])):
            best = (match_count, offset)
    if best is None:
        return None
    return KaymaOnerisi(best[1], baseline, best[0])
