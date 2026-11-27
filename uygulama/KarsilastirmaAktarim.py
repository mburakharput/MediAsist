"""Altyazılar arasında tek satırlık, açıkça onaylanan taslak aktarımlar.

Kaynak referans değişmez; uygulama yalnız çalışma belleğindeki hedef
satırı değiştirir, geri al geçmişine bir işlem ekler. Dosyaya yazmaz.
"""
from copy import deepcopy


def aktarim_onizle(kaynak, hedef, *, tur, kayma_ms=0, olcek=1.0):
    if tur not in ('metin', 'zaman'):
        raise ValueError('Geçersiz aktarım türü.')
    if not isinstance(kaynak, dict) or not isinstance(hedef, dict):
        raise ValueError('Geçersiz altyazı satırı.')
    if tur == 'zaman' and (type(kayma_ms) is not int or not isinstance(olcek, (int, float)) or olcek <= 0):
        raise ValueError('Zaman dönüşümü geçersiz.')
    sonuc = deepcopy(hedef)
    if tur == 'metin':
        if not isinstance(kaynak.get('text'), str):
            raise ValueError('Kaynak metin geçersiz.')
        sonuc['text'] = kaynak['text']
    else:
        # kayma_ms + hedef * olcek = kaynak; inverse transform.
        sonuc['start'] = round((kaynak['start'] - kayma_ms) / olcek)
        sonuc['end'] = round((kaynak['end'] - kayma_ms) / olcek)
        if sonuc['start'] < 0 or sonuc['end'] <= sonuc['start']:
            raise ValueError('Aktarılan zaman aralığı geçersiz.')
    return sonuc
