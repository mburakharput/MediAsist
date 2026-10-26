import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"uygulama"))
from AltyaziOncekiBolumKalibi import recap_caption
from AltyaziOncekiBolum import recap_matches, existing_template

class RecapPronunciationTests(unittest.TestCase):
    def test_spoken_turkish_suffix_and_italic_markup(self):
        self.assertEqual(recap_caption("Breaking.Bad.S01E02.srt",locative="de"),"<i>Breaking Bad'de daha önce...</i>")
        self.assertEqual(recap_caption("Supernatural.S02E03.srt",locative="de"),"<i>Supernatural'de daha önce...</i>")
    def test_selectable_season_and_episode_templates(self):
        self.assertEqual(recap_caption("Breaking.Bad.S01E02.srt",genitive="in",template="X'in önceki bölümlerinde..."),"<i>Breaking Bad'in önceki bölümlerinde...</i>")
        self.assertEqual(recap_caption("Supernatural.S02E03.srt",genitive="ın",template="X'in önceki sezonunda..."),"<i>Supernatural'ın önceki sezonunda...</i>")
        self.assertEqual(recap_caption("Breaking.Bad.S01E02.srt",locative="de",template="X'te geçen sezon..."),"<i>Breaking Bad'de geçen sezon...</i>")

    def test_automatic_locative_and_genitive_for_turkish_title(self):
        self.assertEqual(recap_caption("Kara.Sevda.S01E01.srt"),"<i>Kara Sevda'da daha önce...</i>")
        self.assertEqual(recap_caption("Gönül.Dağı.S02E07.srt",template="X'in önceki bölümlerinde..."),"<i>Gönül Dağı'nın önceki bölümlerinde...</i>")
        self.assertEqual(recap_caption("Çiçek.S01E01.srt"),"<i>Çiçek'te daha önce...</i>")
        self.assertEqual(recap_caption("Ada.S01E01.srt",template="X'in önceki bölümlerinde..."),"<i>Ada'nın önceki bölümlerinde...</i>")

    def test_existing_recap_detection_and_template_preservation(self):
        self.assertTrue(recap_matches("<i>12 Monkeys'de daha önce...</i>"))
        self.assertTrue(recap_matches("Breaking Bad'in önceki bölümlerinde..."))
        self.assertTrue(recap_matches("Long Way Home'da geçen sezon..."))
        self.assertFalse(recap_matches("Eve gideceğim, daha önce anlattım."))
        self.assertEqual(existing_template("Breaking Bad'in önceki bölümlerinde..."), "X'in önceki bölümlerinde...")
        self.assertEqual(existing_template("Long Way Home'da geçen sezon..."), "X'te geçen sezon...")

    def test_common_english_endings_without_manual_suffix_selection(self):
        self.assertEqual(recap_caption("long-way-home-S01E10.srt"), "<i>Long Way Home'da daha önce...</i>")
        self.assertEqual(recap_caption("Breaking.Bad.S01E02.srt"), "<i>Breaking Bad'de daha önce...</i>")
        self.assertEqual(recap_caption("Long.Way.Home.S01E10.srt",template="X'in önceki bölümlerinde..."), "<i>Long Way Home'un önceki bölümlerinde...</i>")

    def test_unknown_title_uses_best_effort_spelling_rules(self):
        self.assertEqual(recap_caption("Unlisted.Show.S01E01.srt"),"<i>Unlisted Show'da daha önce...</i>")
        self.assertEqual(recap_caption("Unlisted.Show.S01E01.srt",locative="da"),"<i>Unlisted Show'da daha önce...</i>")


if __name__=="__main__":unittest.main()
