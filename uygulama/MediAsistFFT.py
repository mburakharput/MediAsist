"""MediAsist ses/altiyazi FFT hizalayicisi.

Algoritma Stephen Macke'nin ffsubsync 0.5.1 FFTAligner uygulamasindan
uyarlanmistir (MIT lisansi). MediAsist yalniz fit_transform kullaniyor.
ffsubsync ve auditok kurulum bagimliligi gerektirmez.

Copyright 2019 Stephen Macke. MIT lisansi:
tasarim/lisanslar/ffsubsync/LICENSE
"""
from __future__ import annotations
import math
import numpy as np

class FailedToFindAlignmentException(Exception):
    pass

class FFTAligner:
    def __init__(self, max_offset_samples=None):
        self.max_offset_samples = max_offset_samples
        self.best_offset_ = None
        self.best_score_ = None
        self.get_score_ = False

    def _eliminate_extreme_offsets_from_solutions(self, convolve, substring):
        convolve = np.copy(convolve)
        if self.max_offset_samples is None:
            return convolve
        def offset_to_index(offset):
            return len(convolve) - 1 + offset - len(substring)
        convolve[:offset_to_index(-self.max_offset_samples)] = float('-inf')
        convolve[offset_to_index(self.max_offset_samples):] = float('-inf')
        return convolve

    def _compute_argmax(self, convolve, substring):
        best_idx = int(np.argmax(convolve))
        self.best_offset_ = len(convolve) - 1 - best_idx - len(substring)
        self.best_score_ = convolve[best_idx]

    def fit(self, refstring, substring, get_score=False):
        refstring, substring = [list(map(int, s)) if isinstance(s, str) else s
                                for s in (refstring, substring)]
        refstring, substring = map(lambda s: 2 * np.array(s).astype(float) - 1,
                                   (refstring, substring))
        if not len(refstring) or not len(substring):
            raise FailedToFindAlignmentException('cannot align empty speech data')
        total_bits = math.log(len(substring) + len(refstring), 2)
        total_length = int(2 ** math.ceil(total_bits))
        extra_zeros = total_length - len(substring) - len(refstring)
        subft = np.fft.fft(np.append(np.zeros(extra_zeros + len(refstring)), substring))
        refft = np.fft.fft(np.flip(np.append(refstring,
                         np.zeros(len(substring) + extra_zeros)), 0))
        convolve = np.real(np.fft.ifft(subft * refft))
        self._compute_argmax(self._eliminate_extreme_offsets_from_solutions(convolve, substring),substring)
        self.get_score_ = get_score
        return self

    def transform(self, *_):
        return (self.best_score_,self.best_offset_) if self.get_score_ else self.best_offset_

    def fit_transform(self, refstring, substring, get_score=False):
        return self.fit(refstring, substring, get_score=get_score).transform(substring)
