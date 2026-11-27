"""Bounded, read-only FFmpeg waveform summary for the existing Studio preview.

The PCM stream is consumed incrementally. No decoded audio is persisted and the
source video is never opened for writing. No new third-party dependency.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import subprocess
import threading
from typing import Callable, Optional

SAMPLE_RATE = 4000
MAX_BINS = 16000
MAX_CACHE = 3
_CACHE: OrderedDict[tuple, 'Waveform'] = OrderedDict()
_LOCK = threading.Lock()


@dataclass(frozen=True)
class Waveform:
    duration_ms: int
    peaks: tuple[float, ...]
    rms: tuple[float, ...]


def cancelled(cancel) -> bool:
    return bool(cancel is not None and (cancel.is_set() if hasattr(cancel, 'is_set') else cancel()))


def _check_cancel(cancel):
    if cancelled(cancel):
        raise InterruptedError('Dalga formu analizi iptal edildi.')


def summarize_samples(samples, *, bucket_samples: int, limit_bins: int = MAX_BINS):
    """Pure helper for tests; same bucket normalization as the stream reader."""
    if not isinstance(bucket_samples, int) or bucket_samples < 1:
        raise ValueError('Geçersiz özet çözünürlüğü.')
    if limit_bins < 1:
        raise ValueError('Geçersiz özet üst sınırı.')
    result = []
    for begin in range(0, len(samples), bucket_samples):
        if len(result) >= limit_bins:
            break
        group = samples[begin:begin + bucket_samples]
        if not group:
            break
        peak = max(abs(int(x)) for x in group) / 32768
        rms = math.sqrt(sum(int(x) ** 2 for x in group) / len(group)) / 32768
        result.append((min(1., peak), min(1., rms)))
    return tuple(x[0] for x in result), tuple(x[1] for x in result)


def _cache_key(path: Path, bins: int):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Video dosyası bulunamadı veya sembolik bağlantı.')
    stat = path.stat()
    return str(path.resolve()), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, bins


def _ffprobe_duration(video: Path, probe: str, cancel):
    _check_cancel(cancel)
    proc = subprocess.run([probe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', str(video)],
                          capture_output=True, timeout=30, check=True)
    _check_cancel(cancel)
    try:
        seconds = float(json.loads(proc.stdout)['format']['duration'])
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError('Video süresi okunamadı.') from exc
    if not math.isfinite(seconds) or seconds <= 0 or seconds > 1000 * 3600:
        raise ValueError('Geçersiz video süresi.')
    return int(round(seconds * 1000))


def extract_waveform(video, cancel=None, progress=None, *, max_bins=MAX_BINS,
                     ffmpeg=None, ffprobe=None):
    """Decode mono PCM into bounded peak/RMS bins; kill subprocess on cancel.

    Duration is established using ffprobe, so long videos keep the same memory
    budget as short videos. The resulting summary is RAM-cached only.
    """
    from BilesenYollari import find_tool
    import numpy as np
    video = Path(video).absolute()
    if not 50 <= max_bins <= MAX_BINS:
        raise ValueError('Özet boyutu desteklenmiyor.')
    key = _cache_key(video, max_bins)
    with _LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return _CACHE[key]
    ffmpeg = ffmpeg or find_tool('ffmpeg')
    ffprobe = ffprobe or find_tool('ffprobe')
    if not ffmpeg or not ffprobe:
        raise FileNotFoundError('Dalga formu için FFmpeg ve FFprobe gerekli.')
    duration_ms = _ffprobe_duration(video, ffprobe, cancel)
    total_samples = math.ceil(duration_ms * SAMPLE_RATE / 1000)
    bucket_samples = max(1, math.ceil(total_samples / max_bins))
    _check_cancel(cancel)
    proc = subprocess.Popen([ffmpeg, '-nostdin', '-v', 'error', '-i', str(video),
                             '-map', '0:a:0', '-vn', '-ac', '1', '-ar', str(SAMPLE_RATE),
                             '-f', 's16le', 'pipe:1'], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                            bufsize=0)
    # A blocking pipe read must still be cancellable if a decoder stalls.
    stop_monitor = threading.Event()
    def monitor_cancel():
        while not stop_monitor.wait(.1):
            if cancelled(cancel):
                if proc.poll() is None:
                    proc.kill()
                return
    watcher = threading.Thread(target=monitor_cancel, name='MediAsist-WaveformCancel', daemon=True)
    watcher.start()
    peaks, rms = [], []
    carry = np.empty(0, dtype='<i2')
    byte_carry = b''
    processed = 0
    try:
        while True:
            _check_cancel(cancel)
            chunk = proc.stdout.read(16384)
            if not chunk:
                break
            payload = byte_carry + chunk
            if len(payload) % 2:
                byte_carry, payload = payload[-1:], payload[:-1]
            else:
                byte_carry = b''
            decoded = np.frombuffer(payload, dtype='<i2')
            processed += len(decoded)
            values = np.concatenate((carry, decoded)) if len(carry) else decoded
            complete = len(values) // bucket_samples
            if complete:
                grouped = values[:complete * bucket_samples].reshape(complete, bucket_samples)
                wide = grouped.astype(np.int32)
                peaks.extend(np.minimum(1., np.max(np.abs(wide), axis=1) / 32768).tolist())
                squared = grouped.astype(np.int64)
                mean_square = np.mean(squared * squared, axis=1, dtype=np.float64)
                rms.extend(np.minimum(1., np.sqrt(mean_square) / 32768).tolist())
                if len(peaks) > max_bins:
                    raise ValueError('Video süresi çözümleme sırasında beklenenden fazla çıktı.')
            consumed = complete * bucket_samples
            carry = values[consumed:].copy()
            if progress:
                progress(min(99, int(processed * 100 / max(1, total_samples))))
        code = proc.wait(timeout=10)
        _check_cancel(cancel)
        if code != 0:
            raise ValueError('Video ses akışı çözümlenemedi; ses izi bulunmayabilir.')
        if len(carry):
            tail = carry.astype(np.int64)
            peaks.append(min(1., float(np.max(np.abs(carry.astype(np.int32)))) / 32768))
            rms.append(min(1., math.sqrt(float(np.mean(tail * tail, dtype=np.float64))) / 32768))
        if not peaks:
            raise ValueError('Videoda okunabilir ses verisi yok.')
        _check_cancel(cancel)
        if _cache_key(video, max_bins) != key:
            raise ValueError('Video analiz sırasında değişti.')
        result = Waveform(duration_ms, tuple(peaks), tuple(rms))
        with _LOCK:
            _CACHE[key] = result
            _CACHE.move_to_end(key)
            while len(_CACHE) > MAX_CACHE:
                _CACHE.popitem(last=False)
        if progress:
            progress(100)
        return result
    finally:
        stop_monitor.set()
        if proc.poll() is None:
            proc.kill()
        proc.stdout.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        watcher.join(timeout=.2)


def clear_cache():
    with _LOCK:
        _CACHE.clear()


def propose_boundary(cue, boundary: str, time_ms: int, duration_ms: int):
    """Return validated candidate without changing the original cue."""
    from AltyaziAraclari import validate_cues
    if boundary not in ('start', 'end') or type(time_ms) is not int:
        raise ValueError('Geçersiz işaretçi.')
    if type(duration_ms) is not int or duration_ms <= 0:
        raise ValueError('Video süresi bilinmiyor.')
    proposed = dict(cue)
    proposed[boundary] = time_ms
    if not 0 <= time_ms <= duration_ms:
        raise ValueError('İşaretçi video sınırlarının dışında.')
    validate_cues([proposed])
    return proposed
