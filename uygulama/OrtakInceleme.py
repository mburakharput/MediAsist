"""Salt okunur ve kanıt türünü koruyan ortak altyazı inceleme kayıtları.

Kaynak SRT ve VAD bulguları aynı olguyu kanıtlamaz; birleştirilmez,
yalnız zaman yakınlığı ayrıca belirtilir. Kalıcı dosya/karar yazılmaz.
"""
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class IncelemeKaydi:
    tur: str
    kaynak: str
    baslangic_ms: int
    bitis_ms: int
    aciklama: str
    kaynak_satirlari: tuple[int, ...] = ()
    hedef_satirlari: tuple[int, ...] = ()
    baglantili: bool = False
    onem: str = ''
    inceleme_durumu: str = 'bekliyor'
    kalite_turu: str = ''


def birlestir(karsilastirma: Sequence = (), konusma: Sequence[dict] = (), *,
              kalite: Sequence = (), yazim: Sequence = (), yakinlik_ms: int = 500) -> list[IncelemeKaydi]:
    """Farklı analizlerden adayları türleri ve kaynaklarını koruyarak sırala."""
    if type(yakinlik_ms) is not int or not 0 <= yakinlik_ms <= 5000:
        raise ValueError('Zaman yakınlığı geçersiz.')
    rows = []
    for entry in karsilastirma:
        first, last = entry.baslangic_ms, entry.bitis_ms
        if type(first) is not int or type(last) is not int or first < 0 or last <= first:
            raise ValueError('Karşılaştırma adayı zamanı geçersiz.')
        if entry.tur not in ('olasi_eksik_ceviri', 'eslesme_belirsiz'):
            raise ValueError('Karşılaştırma adayı türü geçersiz.')
        rows.append(IncelemeKaydi(entry.tur, 'Kaynak SRT karşılaştırması', first, last,
                                  entry.aciklama, tuple(entry.kaynak_satirlari),
                                  tuple(entry.hedef_satirlari)))
    for entry in konusma:
        if not isinstance(entry, dict):
            raise ValueError('Konuşma adayı geçersiz.')
        first, last = entry.get('baslangic_ms'), entry.get('bitis_ms')
        if type(first) is not int or type(last) is not int or first < 0 or last <= first:
            raise ValueError('Konuşma adayı zamanı geçersiz.')
        if entry.get('tur', 'altyazisiz_konusma_adayi') != 'altyazisiz_konusma_adayi':
            raise ValueError('Konuşma adayı türü geçersiz.')
        rows.append(IncelemeKaydi('altyazisiz_konusma_adayi', 'Video konuşma analizi',
                                  first, last, str(entry.get('aciklama') or 'Konuşma aralığı incelemesi.')
                                  + (' ' + ' '.join(entry.get('riskler') or ()) if entry.get('riskler') else ''),
                                  inceleme_durumu=entry.get('inceleme_durumu', 'bekliyor')))
    for entry in kalite:
        first, last = entry.baslangic_ms, entry.bitis_ms
        if type(first) is not int or type(last) is not int or first < 0 or last <= first:
            raise ValueError('Kalite bulgusu zamanı geçersiz.')
        rows.append(IncelemeKaydi('kalite_uyarisi', 'Mevcut kalite denetimi', first, last,
                                  entry.aciklama, (), tuple(entry.hedef_satirlari),
                                  False, entry.onem, 'bekliyor', entry.tur))
    for entry in yazim:
        first, last = entry.baslangic_ms, entry.bitis_ms
        if type(first) is not int or type(last) is not int or first < 0 or last <= first:
            raise ValueError('Yazım bulgusu zamanı geçersiz.')
        rows.append(IncelemeKaydi('yazim_uyarisi', 'Mevcut Türkçe denetimi', first, last,
                                  entry.aciklama, (), tuple(entry.hedef_satirlari),
                                  False, entry.onem))
    # Only annotate temporal co-occurrence; never infer that VAD proves untranslated speech.
    compare = [i for i, row in enumerate(rows) if row.kaynak == 'Kaynak SRT karşılaştırması']
    speech = [i for i, row in enumerate(rows) if row.kaynak == 'Video konuşma analizi']
    linked = set()
    for i in compare:
        a = rows[i]
        for j in speech:
            b = rows[j]
            if max(a.baslangic_ms, b.baslangic_ms) <= min(a.bitis_ms, b.bitis_ms) + yakinlik_ms:
                linked.update((i, j))
    if linked:
        from dataclasses import replace
        rows = [replace(row, baglantili=i in linked) for i, row in enumerate(rows)]
    return sorted(rows, key=lambda item: (item.baslangic_ms, item.bitis_ms, item.kaynak))
