"""Faz 3: kalite incelemesinin salt okunur, test edilebilir karar/öneri katmanı.

Öneriler kendiliğinden uygulanmaz. Güvenli çakışma önerisi, uygulamadaki
AltyaziCakisma.suggest algoritmasını yeniden kullanır.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from AltyaziAraclari import validate_cues
from AltyaziCakisma import suggest

DURUMLAR = ('bekliyor', 'incelendi', 'yok_sayildi')
ONEMLER = ('Yüksek', 'Orta', 'Düşük', 'Bilgi')


@dataclass(frozen=True)
class KaliteOnerisi:
    sonrasinda: list[dict]
    degisen_satirlar: tuple[int, ...]
    aciklama: str


def kaynak_parmak_izi(path, cues):
    """Dosya yolu ve tüm çalışma kopyası verileri değişirse kararlar geçersizdir."""
    validate_cues(cues)
    identity = str(Path(path).resolve()) if path else ''
    payload = json.dumps([identity, cues], ensure_ascii=False, sort_keys=True,
                         separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def bulgu_anahtari(bulgu):
    return (bulgu.tur, bulgu.baslangic_ms, bulgu.bitis_ms,
            tuple(bulgu.hedef_satirlari), bulgu.aciklama)


def kalite_onerisi(cues, bulgu):
    """Yalnız emniyetli çakışma algoritması bir değişiklik önerebilir.

    Kısa süre, uzun satır, yazım ve etiket uyarılarında bağlamı tahmin
    ederek otomatik düzeltme yapılmaz.
    """
    if bulgu.tur != 'Zaman çakışması':
        return None
    original = copy.deepcopy(cues)
    validate_cues(original)
    after, remaining = suggest(original)
    changed = tuple(i for i, (before, result) in enumerate(zip(original, after))
                    if before != result)
    if not changed or not any(i in changed for i in bulgu.hedef_satirlari):
        return None
    explanation = (f'{len(changed)} satırın zamanlaması için mevcut güvenli çakışma aracı öneri sundu. '
                   f'{len(remaining)} çakışma manuel inceleme gerektirebilir. '
                   'Uygulamadan önce videoyu kontrol edin.')
    return KaliteOnerisi(after, changed, explanation)
