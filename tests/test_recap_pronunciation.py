import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"uygulama"))
from AltyaziOncekiBolumKalibi import recap_caption

class RecapPronunciationTests(unittest.TestCase):
    def test_spoken_turkish_suffix_and_italic_markup(self):
        self.assertEqual(recap_caption("Breaking.Bad.S01E02.srt",locative="de"),"<i>Breaking Bad'de daha önce...</i>")
        self.assertEqual(recap_caption("Supernatural.S02E03.srt",locative="de"),"<i>Supernatural'de daha önce...</i>")
    def test_selectable_season_and_episode_templates(self):
        self.assertEqual(recap_caption("Breaking.Bad.S01E02.srt",genitive="in",template="X'in önceki bölümlerinde..."),"<i>Breaking Bad'in önceki bölümlerinde...</i>")
        self.assertEqual(recap_caption("Supernatural.S02E03.srt",genitive="ın",template="X'in önceki sezonunda..."),"<i>Supernatural'ın önceki sezonunda...</i>")
        self.assertEqual(recap_caption("Breaking.Bad.S01E02.srt",locative="de",template="X'te geçen sezon..."),"<i>Breaking Bad'de geçen sezon...</i>")

    def test_unknown_title_requires_explicit_suffix(self):
        with self.assertRaises(ValueError):recap_caption("Unlisted.Show.S01E01.srt")
        self.assertEqual(recap_caption("Unlisted.Show.S01E01.srt",locative="da"),"<i>Unlisted Show'da daha önce...</i>")

if __name__=="__main__":unittest.main()
