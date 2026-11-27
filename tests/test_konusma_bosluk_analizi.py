import sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
import numpy as np
import KonusmaBoslukAnalizi as K


def speech(seconds=12):
    return np.zeros(seconds*100,dtype=bool)

class KonusmaBoslukTests(unittest.TestCase):
    def test_clear_unsubtitled_speech(self):
        data=speech();data[200:450]=True
        rows=K.adaylari_bul(data,[])
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0].baslangic_ms,rows[0].bitis_ms),(2000,4500))
    def test_short_sound_rejected(self):
        data=speech();data[200:275]=True
        self.assertEqual(K.adaylari_bul(data,[]),[])
    def test_subtitle_overlap_rejected(self):
        data=speech();data[200:450]=True
        self.assertEqual(K.adaylari_bul(data,[dict(start=3000,end=3500,text='x')]),[])
    def test_near_subtitle_rejected(self):
        data=speech();data[200:330]=True
        self.assertEqual(K.adaylari_bul(data,[dict(start=3500,end=4500,text='x')]),[])
    def test_merged_short_silence(self):
        data=speech();data[200:300]=True;data[315:425]=True
        rows=K.adaylari_bul(data,[])
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0].baslangic_ms,rows[0].bitis_ms),(2000,4250))
    def test_long_silence_split(self):
        data=speech();data[100:280]=True;data[450:650]=True
        self.assertEqual(len(K.adaylari_bul(data,[])),2)
    def test_low_density_rejected(self):
        data=speech();data[100:120]=True;data[140:160]=True;data[180:200]=True;data[220:240]=True
        self.assertEqual(K.adaylari_bul(data,[],en_fazla_sessizlik_ms=200),[])
    def test_bad_input_and_mismatched_timeline(self):
        data=speech()
        for value in (np.ones(100),np.ones((2,100),bool)):
            with self.assertRaises(ValueError):K.adaylari_bul(value,[])
        with self.assertRaises(ValueError):K.adaylari_bul(data,[dict(start=500,end=120000,text='x')])
        with self.assertRaises(ValueError):K.adaylari_bul(data,[],en_az_doluluk=float('nan'))
    def test_empty_and_silent(self):
        self.assertEqual(K.adaylari_bul([],[]),[])
        self.assertEqual(K.adaylari_bul(speech(),[]),[])
    def test_cancelled(self):
        import threading
        cancel=threading.Event();cancel.set()
        from GuvenliDosya import Cancelled
        with self.assertRaises(Cancelled):K.adaylari_bul(speech(),[],cancel=cancel)
    def test_srt_read_only_and_source_changed(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import OtomatikSenkron as O
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);video=root/'v.mkv';video.write_bytes(b'video')
            srt=root/'a.srt';srt.write_bytes(O.encode([dict(start=0,end=1000,text='Test')]))
            original=srt.read_bytes()
            data=speech();data[200:450]=True
            with patch('OtomatikSenkron.speech_activity',return_value=(data,'Kanal 0')):
                result=K.video_ile_incele(video,srt)
                self.assertEqual(len(result['adaylar']),1)
                self.assertEqual(srt.read_bytes(),original)
            def change(*args):
                srt.write_bytes(original+b'!');return data,'Kanal 0'
            with patch('OtomatikSenkron.speech_activity',side_effect=change):
                with self.assertRaises(ValueError):K.video_ile_incele(video,srt)

if __name__=='__main__':unittest.main()
