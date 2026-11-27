"""FPS/kurgu farkları için salt okunur, temkinli zaman tabanı ön kontrolü.

Metin içeriğinden çeviri yargısı üretmez. Satır sırasını yalnız yeterince
benzer iki dosyada ipucu olarak kullanır. Otomatik zaman değiştirmez.
"""
from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from math import isfinite
from AltyaziKarsilastirma import _check, karsilastir


@dataclass(frozen=True)
class ZamanTabaniUyarisi:
    tur: str                  # fps_suphesi | farkli_kurgu_suphesi
    aciklama: str
    onerilen_olcek: float | None = None
    kaynak_eslesme: int = 0
    onerilen_eslesme: int = 0


# Hedef saniyeyi kaynak saniyesine dönüştüren olası oranlar.
OLCEKLER = (("25 → 24", 25 / 24),
            ("24 → 25", 24 / 25),
            ("23.976 → 25", (24000 / 1001) / 25),
            ("25 → 23.976", 25 / (24000 / 1001)))


def _eslesen_sayisi(matches):
    return sum(len(row.kaynak) for row in matches if row.durum == 'eslesti'
               and row.guven in ('yuksek', 'orta'))


def _yayilim(values):
    center = median(values)
    return max(abs(value - center) for value in values)


def zaman_tabani_uyarilari(kaynak, hedef, *, mevcut_olcek=1., kayma_ms=0):
    """Sadece yüksek kanıtlı şüpheleri raporla; önerileri asla uygulama.

    FPS: Normal zaman eksenine göre en az dört ilave güçlü eşleşme ve en az
    %70 kaynak kapsamı sağlanmalıdır. Farklı kurgu: benzer satır sayısı ve
    sürelerinden oluşan iki ayrı yarıda *sabit fakat farklı* kaymalar olmalı.
    """
    _check(kaynak)
    _check(hedef)
    if (type(kayma_ms) is not int or type(mevcut_olcek) not in (int, float) or
            not isfinite(mevcut_olcek) or not .8 <= mevcut_olcek <= 1.2):
        raise ValueError('Zaman ölçeği veya kayması geçersiz.')
    if len(kaynak) < 8 or len(hedef) < 8 or len(kaynak) > 600 or len(hedef) > 600:
        return []
    # Farklı satır sayıları büyükse sıralı aralıkları aynı konuşmalar gibi
    # değerlendirmek güvenilmezdir; yanlış kurgu/FPS teşhisinden kaçın.
    if abs(len(kaynak) - len(hedef)) > max(2, int(.08 * max(len(kaynak), len(hedef)))):
        return []
    normal = _eslesen_sayisi(karsilastir(kaynak, hedef, olcek=mevcut_olcek,
                                          kayma_ms=kayma_ms))
    result = []
    if abs(mevcut_olcek - 1.) < 1e-9 and kayma_ms == 0:
        candidates = []
        for name, scale in OLCEKLER:
            score = _eslesen_sayisi(karsilastir(kaynak, hedef, olcek=scale))
            if score >= normal + 4 and score >= 6 and score / len(kaynak) >= .7:
                candidates.append((score, name, scale))
        if candidates:
            score, label, scale = max(candidates, key=lambda item: item[0])
            # Benzer orandaki seçenekler aynı zaman tabanı sınıfının
            # yakın varyantları olabilir; kullanıcı doğru FPS'yi doğrulamalı.
            result.append(ZamanTabaniUyarisi(
                'fps_suphesi',
                f'Olası FPS zaman tabanı farkı ({label}, ölçek {scale:.6f}). '
                'Önce video FPS değerlerini ve dosya sürümlerini doğrulayın; '
                'bu yalnızca bir inceleme önerisidir.',
                scale, normal, score))
    # Aynı sıradaki satırların süreleri çok benziyorsa iki yarı için ayrı
    # kayma medyanlarını incele. Değişken ve belirsiz kaymayı kurgu sayma.
    count = min(len(kaynak), len(hedef))
    if count >= 10 and not result and abs(mevcut_olcek - 1.) < 1e-9 and kayma_ms == 0:
        # Sadece neredeyse aynı satır sayılı dosyaları referans al.
        if len(kaynak) == len(hedef):
            first, second = [], []
            for idx in range(count):
                a, b = kaynak[idx], hedef[idx]
                if abs((a['end'] - a['start']) - (b['end'] - b['start'])) > 250:
                    continue
                dest = first if idx < count // 2 else second
                dest.append(a['start'] - b['start'])
            if (len(first) >= 4 and len(second) >= 4 and
                    _yayilim(first) <= 300 and _yayilim(second) <= 300 and
                    abs(median(first) - median(second)) >= 2000):
                result.append(ZamanTabaniUyarisi(
                    'farkli_kurgu_suphesi',
                    'Altyazının farklı bölümlerinde farklı zaman kaymaları var. '
                    'Farklı kurgu, kesilmiş sahne veya parça bazlı senkronizasyon '
                    'olabilir; eksik çeviri adaylarını doğrulamadan değerlendirmeyin.'))
    return result
