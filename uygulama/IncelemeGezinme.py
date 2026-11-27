"""İnceleme kayıtlarından editör/video konumuna güvenli, salt okunur gezinme.

Eşleştirme zamanı ile video zamanı farklı olabilir. Bu nedenle video için
kaynak/hizalama düzlemi yerine ilgili editörün gerçek SRT zamanı seçilir.
"""
from __future__ import annotations


def kayit_hedefi(kayit, *, kaynak_sayisi: int, hedef_sayisi: int, aktif_sayisi: int):
    """(hangi_editör, satır_indisi, kayıt_zamanı) veya None döndür.

    Yazım/kalite sonuçlarının hedef indisleri etkin editöre aittir;
    iki SRT karşılaştırmasının hedef indisleri ikinci sütuna aittir.
    """
    if kayit.tur in ('olasi_eksik_ceviri', 'eslesme_belirsiz'):
        for label, indices, count in (
            ('hedef', kayit.hedef_satirlari, hedef_sayisi),
            ('kaynak', kayit.kaynak_satirlari, kaynak_sayisi),
        ):
            if indices and type(indices[0]) is int and 0 <= indices[0] < count:
                return label, indices[0], kayit.baslangic_ms
        return None
    if kayit.tur in ('kalite_uyarisi', 'yazim_uyarisi'):
        indices = kayit.hedef_satirlari
        if indices and type(indices[0]) is int and 0 <= indices[0] < aktif_sayisi:
            return 'aktif', indices[0], kayit.baslangic_ms
    if kayit.tur == 'altyazisiz_konusma_adayi':
        return 'aktif', None, kayit.baslangic_ms
    return None


def video_zamani(kayit, cue=None):
    """Videoda yanlış hizalama zamanına gitmemek için gerçek cue öncelikli."""
    if cue is not None:
        start = cue.get('start') if isinstance(cue, dict) else None
        if type(start) is int and start >= 0:
            return start
    if type(kayit.baslangic_ms) is not int or kayit.baslangic_ms < 0:
        raise ValueError('Geçersiz video konumu.')
    return kayit.baslangic_ms
