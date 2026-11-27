"""Karşılaştırma sonuçlarından salt okunur eksik çeviri inceleme adayları.

Bir kaynak SRT boşluğu çevirinin eksik olduğunu kanıtlamaz. Konuşma/VAD
analizi bu modülde yapılmaz; farklı kurgu ve genel kayma kullanıcıca incelenir.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from AltyaziKarsilastirma import Eslesme


@dataclass(frozen=True)
class IncelemeAdayi:
    eslesme_indisi: int
    tur: str            # olasi_eksik_ceviri | eslesme_belirsiz
    aciklama: str
    kaynak_satirlari: tuple[int, ...]
    hedef_satirlari: tuple[int, ...]
    baslangic_ms: int
    bitis_ms: int

    def as_dict(self) -> dict:
        return {
            'eslesme_indisi': self.eslesme_indisi,
            'tur': self.tur,
            'aciklama': self.aciklama,
            'kaynak_satirlari': [i + 1 for i in self.kaynak_satirlari],
            'hedef_satirlari': [i + 1 for i in self.hedef_satirlari],
            'baslangic_ms': self.baslangic_ms,
            'bitis_ms': self.bitis_ms,
        }


def adaylari_bul(eslesmeler: Sequence[Eslesme], *, en_az_sure_ms: int = 500,
                 belirsizleri_dahil_et: bool = True) -> list[IncelemeAdayi]:
    """Zaman eşleştirmesi üzerine inceleme listesi oluştur; hiçbir şeyi düzeltme.

    Kısa boşluklar gürültü yaratmasın diye filtrelenir. Belirsiz eşleşmeler
    'eksik çeviri' diye değil, ayrı inceleme türüyle gösterilir.
    """
    if type(en_az_sure_ms) is not int or not 0 <= en_az_sure_ms <= 60_000:
        raise ValueError('Asgari süre 0 ile 60000 ms arasında olmalı.')
    if type(belirsizleri_dahil_et) is not bool:
        raise ValueError('Belirsiz eşleşme seçimi geçersiz.')
    results = []
    for idx, entry in enumerate(eslesmeler):
        if not isinstance(entry, Eslesme):
            raise TypeError('Yalnız karşılaştırma eşleşmeleri kabul edilir.')
        if entry.durum == 'kaynak_eksik' and entry.kaynak:
            if entry.bitis_ms - entry.baslangic_ms < en_az_sure_ms:
                continue
            results.append(IncelemeAdayi(
                idx, 'olasi_eksik_ceviri',
                'Kaynak altyazı satırının hedefte zaman bakımından karşılığı bulunamadı. '
                'Farklı kurgu, FPS veya zaman kayması olasılığını kontrol edin.',
                entry.kaynak, entry.hedef, entry.baslangic_ms, entry.bitis_ms))
        elif belirsizleri_dahil_et and entry.durum == 'belirsiz':
            results.append(IncelemeAdayi(
                idx, 'eslesme_belirsiz',
                'Zaman aralıkları birden fazla satırla örtüşüyor veya eşleşme zayıf. '
                'Eksik çeviri sonucuna varmadan önce iki tarafı inceleyin.',
                entry.kaynak, entry.hedef, entry.baslangic_ms, entry.bitis_ms))
    return results


def belirsizlikle_isaretle(adaylar: Sequence[IncelemeAdayi], *,
                          sabit_kayma_suphesi: bool = False,
                          zaman_tabani_suphesi: bool = False) -> list[IncelemeAdayi]:
    """Şüpheli zaman tabanında 'eksik çeviri' teşhisini askıya al.

    Dosyalara, eşleşmelere veya özgün adaylara dokunmaz. Kullanıcı FPS/kayma
    kontrolünden sonra yeniden karşılaştırma yapmalıdır.
    """
    from dataclasses import replace
    if type(sabit_kayma_suphesi) is not bool or type(zaman_tabani_suphesi) is not bool:
        raise ValueError('Şüphe bayrakları boolean olmalıdır.')
    if not sabit_kayma_suphesi and not zaman_tabani_suphesi:
        return list(adaylar)
    result = []
    for aday in adaylar:
        if not isinstance(aday, IncelemeAdayi):
            raise TypeError('İnceleme adayı bekleniyor.')
        if aday.tur == 'olasi_eksik_ceviri':
            reason = ('Sabit kayma' if sabit_kayma_suphesi else '')
            if zaman_tabani_suphesi:
                reason += (' / ' if reason else '') + 'FPS veya farklı kurgu'
            result.append(replace(aday, tur='eslesme_belirsiz',
                aciklama=reason + ' şüphesi: bu boşluk henüz eksik çeviri sayılamaz. '
                         'Zamanlamayı doğrulayıp yeniden karşılaştırın.'))
        else:
            result.append(aday)
    return result
