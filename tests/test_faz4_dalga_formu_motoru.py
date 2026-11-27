"""Faz 4: bounded audio summaries, source protection, cancellation, timing guards."""
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
from SesDalgaFormu import (MAX_BINS, Waveform, clear_cache, extract_waveform,
                           propose_boundary, summarize_samples)


class FakeProcess:
    def __init__(self, pcm, code=0):
        self.stdout = io.BytesIO(pcm)
        self.code = code
        self.killed = False
        self.finished = False
    def poll(self):
        return self.code if self.finished else None
    def kill(self):
        self.killed = True
        self.finished = True
    def wait(self, timeout=None):
        self.finished = True
        return self.code


class WaveformTests(unittest.TestCase):
    def setUp(self):
        clear_cache()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.video = Path(self.temp.name) / 'episode.mkv'
        self.video.write_bytes(b'test-video-source')

    def _extract(self, pcm, duration=1.0, *, cancel=None, process_code=0, progress=None):
        process = FakeProcess(pcm, process_code)
        fake_result = type('Result', (), {'stdout': json.dumps({'format': {'duration': str(duration)}}).encode()})
        with patch('SesDalgaFormu.subprocess.run', return_value=fake_result), \
             patch('SesDalgaFormu.subprocess.Popen', return_value=process):
            result = extract_waveform(self.video, cancel=cancel, progress=progress,
                                      ffmpeg='fake-ffmpeg', ffprobe='fake-ffprobe',max_bins=200)
        return result,process

    def test_normalized_peaks_rms(self):
        peak,rms=summarize_samples([0, 32767,-32768,0],bucket_samples=2)
        self.assertEqual(len(peak),2)
        self.assertGreater(peak[1],.99)
        self.assertLessEqual(max(peak),1)
        self.assertGreater(rms[1],.7)

    def test_empty_samples(self):
        self.assertEqual(summarize_samples([],bucket_samples=3),((),()))

    def test_invalid_resolution(self):
        with self.assertRaises(ValueError):summarize_samples([1],bucket_samples=0)

    def test_extract_keeps_source_bytes(self):
        before=self.video.read_bytes()
        wave,proc=self._extract(struct.pack('<4000h', *([8192]*4000)))
        self.assertIsInstance(wave,Waveform)
        self.assertEqual(wave.duration_ms,1000)
        self.assertLessEqual(len(wave.peaks),200)
        self.assertGreater(max(wave.peaks),.24)
        self.assertEqual(self.video.read_bytes(),before)

    def test_cache_skips_decode(self):
        self._extract(struct.pack('<4000h', *([1000]*4000)))
        with patch('SesDalgaFormu.subprocess.Popen', side_effect=AssertionError('cache miss')):
            result=extract_waveform(self.video,ffmpeg='unused',ffprobe='unused',max_bins=200)
        self.assertTrue(result.peaks)

    def test_cache_invalidates_on_source_change(self):
        self._extract(struct.pack('<4000h', *([1000]*4000)))
        self.video.write_bytes(b'source modified')
        with patch('SesDalgaFormu.subprocess.Popen',side_effect=RuntimeError('new decode')) as mocked, \
             patch('SesDalgaFormu.subprocess.run',return_value=type('R',(),{'stdout':b'{"format":{"duration":"1"}}'})()):
            with self.assertRaises(RuntimeError):extract_waveform(self.video,ffmpeg='x',ffprobe='y',max_bins=200)
            mocked.assert_called_once()

    def test_cancel_before_process(self):
        event=threading.Event();event.set()
        with self.assertRaises(InterruptedError):self._extract(b'1234',cancel=event)

    def test_ffmpeg_failure_not_silently_accepted(self):
        with self.assertRaisesRegex(ValueError,'ses akışı'):
            self._extract(b'\0\0'*400,process_code=1)

    def test_silent_audio_is_valid_waveform(self):
        wave,_=self._extract(b'\0\0'*4000)
        self.assertTrue(wave.peaks)
        self.assertEqual(max(wave.peaks),0)

    def test_missing_audio_rejected(self):
        with self.assertRaisesRegex(ValueError,'ses verisi'):
            self._extract(b'')

    def test_boundary_preview_copy(self):
        original={'start':1000,'end':3000,'text':'Merhaba'}
        result=propose_boundary(original,'start',900,5000)
        self.assertEqual(result['start'],900)
        self.assertEqual(original['start'],1000)

    def test_reject_invalid_and_crossed_boundary(self):
        cue={'start':1000,'end':3000,'text':'Metin'}
        for label,number in (('start',3000),('end',1000),('start',-1),('end',6000)):
            with self.subTest(label=label,number=number),self.assertRaises(ValueError):
                propose_boundary(cue,label,number,5000)

    def test_reject_symlink(self):
        target=Path(self.temp.name)/'alias.mkv'
        try:target.symlink_to(self.video)
        except OSError:self.skipTest('symlink unavailable')
        with self.assertRaises(ValueError):extract_waveform(target,ffmpeg='x',ffprobe='y')


if __name__=='__main__':unittest.main()
