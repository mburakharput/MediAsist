"""Salt okunur ses etkinliği / altyazı boşluğu incelemesi.

WebRTC VAD konuşma doğruluğu veya çeviri doğruluğu kanıtlamaz.
Burada tespit edilenler kullanıcıya sunulacak *adaylardır*, düzeltme değildir.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import math
from typing import Sequence

RATE = 100  # OtomatikSenkron.speech_activity ile aynı örnekleme: 10 ms
MAX_SECONDS = 8 * 3600


@dataclass(frozen=True)
class KonusmaAdayi:
    baslangic_ms: int
    bitis_ms: int
    konusma_orani: float
    tur: str = 'altyazisiz_konusma_adayi'
    guven: str = 'dusuk'  # VAD bir konuşma tanıyıcı değildir.
    riskler: tuple[str, ...] = ()
    aciklama: str = ('Ses etkinliği tespit edildi; eşleşen altyazı bulunamadı. '
                     'Müzik, arka plan sesi, yanlış senkron veya bilinçli atlama olabilir.')

    def as_dict(self):
        return asdict(self)


def _cues(cues: Sequence[dict], duration: int) -> list[tuple[int, int]]:
    intervals = []
    for cue in cues:
        if not isinstance(cue, dict):
            raise TypeError('SRT satırları sözlük olmalıdır.')
        first, last = cue.get('start'), cue.get('end')
        if type(first) is not int or type(last) is not int or first < 0 or last <= first:
            raise ValueError('SRT zaman aralığı geçersiz.')
        if last > duration + 2000:
            raise ValueError('Altyazı süresi video sınırını aşıyor; farklı kurgu olabilir.')
        intervals.append((first, last))
    return sorted(intervals)


def adaylari_bul(speech, cues: Sequence[dict], *, en_az_konusma_ms=1200,
                 en_fazla_sessizlik_ms=250, altyazi_toleransi_ms=300,
                 en_az_doluluk=0.65, cancel=None,
                 uzun_sure_uyarisi_ms=30000) -> list[KonusmaAdayi]:
    """10 ms VAD işaretlerinden konservatif inceleme adayları oluştur.

    Normalleştirme yalnız zaman aralıkları düzeyinde gerçekleşir. Dosya kaydı
    yapılmaz. FPS/kayma önceden değerlendirilmediyse sonuçlar kesin sayılamaz.
    """
    from GuvenliDosya import check_cancel
    import numpy as np
    if any(type(v) is not int for v in (en_az_konusma_ms, en_fazla_sessizlik_ms,
                                       altyazi_toleransi_ms)):
        raise ValueError('Zaman sınırları tamsayı olmalı.')
    if not 300 <= en_az_konusma_ms <= 10000 or not 0 <= en_fazla_sessizlik_ms <= 2000 \
            or not 0 <= altyazi_toleransi_ms <= 3000:
        raise ValueError('Analiz eşikleri geçersiz.')
    if type(uzun_sure_uyarisi_ms) is not int or not 5000 <= uzun_sure_uyarisi_ms <= 120000:
        raise ValueError('Uzun etkinlik eşiği geçersiz.')
    if type(en_az_doluluk) not in (int, float) or not math.isfinite(en_az_doluluk) \
            or not .5 <= en_az_doluluk <= 1.:
        raise ValueError('Konuşma doluluk eşiği geçersiz.')
    values = np.asarray(speech)
    if values.size == 0:
        return []
    if values.ndim != 1 or values.dtype.kind != 'b' or len(values) > MAX_SECONDS * RATE:
        raise ValueError('VAD verisi tek boyutlu boolean ve en fazla 8 saat olmalı.')
    if not len(values):
        return []
    duration = len(values)*10
    intervals = _cues(cues, duration)
    check_cancel(cancel)
    # Vectorize contiguous true regions; avoid Python per-sample loops.
    edges = np.diff(np.pad(values.astype(np.int8), (1,1)))
    begins = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1)
    if not len(begins): return []
    gap_frames = en_fazla_sessizlik_ms // 10
    runs=[]
    lo,hi = int(begins[0]),int(ends[0])
    for b,e in zip(begins[1:],ends[1:]):
        check_cancel(cancel)
        b,e=int(b),int(e)
        if b-hi <= gap_frames: hi=e
        else: runs.append((lo,hi)); lo,hi=b,e
    runs.append((lo,hi))
    candidates=[]
    # Merge subtitle ranges with tolerance once, then advance monotonically.
    padded=[]
    for start,end in intervals:
        lo=max(0,start-altyazi_toleransi_ms)
        hi=min(duration,end+altyazi_toleransi_ms)
        if padded and lo <= padded[-1][1]:
            padded[-1]=(padded[-1][0],max(padded[-1][1],hi))
        else: padded.append((lo,hi))
    pos=0
    for start,end in runs:
        check_cancel(cancel)
        start_ms,end_ms=start*10,end*10
        if end_ms-start_ms < en_az_konusma_ms: continue
        occupancy=float(np.count_nonzero(values[start:end]))/(end-start)
        if occupancy < en_az_doluluk: continue
        while pos < len(padded) and padded[pos][1] <= start_ms: pos+=1
        j=pos
        covered=False
        while j < len(padded) and padded[j][0] < end_ms:
            if padded[j][1] > start_ms:
                covered=True
                break
            j+=1
        if covered: continue
        # VAD cannot distinguish foreground dialogue from music, TV, or background speech.
        # Treat anomalously continuous or fragmented regions as lower-confidence review only.
        duration_ms = end_ms - start_ms
        risk = []
        if duration_ms >= uzun_sure_uyarisi_ms:
            risk.append('Uzun kesintisiz ses etkinliği: müzik/gürültü olasılığını dinleyerek değerlendirin.')
        if occupancy < 0.8:
            risk.append('Parçalı ses etkinliği: arka plan konuşması veya gürültü olabilir.')
        # Never output "high confidence" from VAD alone.
        confidence = 'dusuk' if risk else 'orta'
        candidates.append(KonusmaAdayi(start_ms, end_ms, round(occupancy,3),
                                       guven=confidence, riskler=tuple(risk)))
    return candidates


def video_ile_incele(video, srt, *, cancel=None, progress=None, **kwargs):
    """İzole dosya incelemesi; kaynakları ve çalıştırma kimliklerini kontrol et.

    Büyük videolarda ses çıkarımı mevcut OtomatikSenkron yordamınca yapılır;
    çağıran, bu uzun işi Qt ana iş parçacığı dışında yürütmelidir.
    """
    from OtomatikSenkron import speech_activity, identity, digest
    from AltyaziMotoru import read_srt
    from GuvenliDosya import check_cancel
    video,srt=Path(video),Path(srt)
    v_before=identity(video)
    s_before=identity(srt)
    s_hash=digest(srt.read_bytes())
    _raw,cues=read_srt(srt)
    check_cancel(cancel)
    speech,stream=speech_activity(video,cancel,progress)
    check_cancel(cancel)
    result=adaylari_bul(speech,cues,cancel=cancel,**kwargs)
    if identity(video)!=v_before or identity(srt)!=s_before or digest(srt.read_bytes())!=s_hash:
        raise ValueError('Kaynaklar analiz sırasında değişti; sonuçlar geçersiz.')
    return {'video':str(video),'altyazi':str(srt),'ses_kanali':stream,
            'adaylar':[r.as_dict() for r in result], 'durum':'inceleme_adayi',
            'uyari':'VAD müzik veya arka plan sesini konuşmadan kesin ayıramaz. FPS ve zaman kaymasını kontrol edin.'}
