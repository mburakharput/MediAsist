"""Subtitle formatting, selection spans, and loss-aware source updates."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"uygulama"))
from AltyaziBicimIslemleri import transform
from AltyaziMotoru import read_srt,save_srt_in_place


class SelectionFormattingTests(unittest.TestCase):
    def test_partial_and_full_markup(self):
        self.assertEqual(transform("Merhaba dünya","İtalik",8,13),"Merhaba <i>dünya</i>")
        self.assertEqual(transform("Merhaba","Kalın"),"<b>Merhaba</b>")
        self.assertEqual(transform("Merhaba","Kalın + italik + sarı"),'<i><b><font color="#ffff00">Merhaba</font></b></i>')

    def test_positions_notes_and_prefix_suffix(self):
        self.assertEqual(transform("Selam","Üste al (\\an8)"),"{\\an8}Selam")
        self.assertEqual(transform("{\\an8}Selam","Alta al (\\an2)"),"{\\an2}Selam")
        self.assertEqual(transform("{\\an2}Selam","Konumu kaldır"),"Selam")
        self.assertEqual(transform("Söz","Müzik ♪"),"♪ Söz ♪")
        self.assertEqual(transform("Söz","Müzik ♫",0,0),"♫  ♫Söz")

    def test_turkish_case_and_insert_in_middle(self):
        self.assertEqual(transform("istanbul ızmir","BÜYÜK HARF"),"İSTANBUL IZMİR")
        self.assertEqual(transform("IŞIK İSTANBUL","küçük harf"),"ışık istanbul")
        self.assertEqual(transform("Selam","Konuşma çizgisi",0,0),"— Selam")


class InPlaceWriteTests(unittest.TestCase):
    def test_preserves_original_filename_and_readability(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"demo.srt"
            path.write_bytes("1\r\n00:00:01,000 --> 00:00:02,000\r\nMerhaba\r\n".encode("utf-8-sig"))
            raw,cues=read_srt(path)
            cues[0]["text"]="Merhaba ♪"
            written=save_srt_in_place(path,raw,cues)
            self.assertEqual(written,path.read_bytes())
            self.assertEqual(read_srt(path)[1][0]["text"],"Merhaba ♪")
            self.assertEqual(sorted(p.name for p in Path(folder).iterdir()),["demo.srt"])
            self.assertIn(b"\r\n",written)

    def test_rejects_external_change_without_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"demo.srt"
            path.write_bytes(b"1\n00:00:01,000 --> 00:00:02,000\nHello\n")
            raw,cues=read_srt(path)
            path.write_bytes(b"external change")
            with self.assertRaises(ValueError):save_srt_in_place(path,raw,cues)
            self.assertEqual(path.read_bytes(),b"external change")

    def test_blank_draft_not_written_as_invalid_srt(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"demo.srt"
            path.write_bytes(b"1\n00:00:01,000 --> 00:00:02,000\nHello\n")
            raw,cues=read_srt(path)
            cues.insert(1,dict(start=2500,end=3000,text=""))
            with self.assertRaises(ValueError):save_srt_in_place(path,raw,cues)
            self.assertEqual(path.read_bytes(),raw)


if __name__=="__main__":unittest.main()
