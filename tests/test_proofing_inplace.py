import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"uygulama"))
from AltyaziMotoru import read_srt
from AltyaziYazimKayit import apply_review_to_source
from OnarmaOnizleme import Review

class ProofingSourceTests(unittest.TestCase):
    def test_write_reviewed_text_in_place_without_extra_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"deneme.srt"
            path.write_text("1\n00:00:01,000 --> 00:00:02,000\nMerhaba dünya.\n",encoding="utf-8")
            review=Review.load(path)
            review.cue_text=lambda index:"Merhaba arkadaşlar."
            apply_review_to_source(review)
            self.assertEqual(read_srt(path)[1][0]["text"],"Merhaba arkadaşlar.")
            self.assertEqual([p.name for p in Path(directory).iterdir()],["deneme.srt"])

    def test_reject_modified_source(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"deneme.srt"
            path.write_text("1\n00:00:01,000 --> 00:00:02,000\nMerhaba.\n",encoding="utf-8")
            review=Review.load(path)
            path.write_text("1\n00:00:01,000 --> 00:00:02,000\nDış değişiklik.\n",encoding="utf-8")
            with self.assertRaises(ValueError):apply_review_to_source(review)
            self.assertIn("Dış değişiklik",path.read_text(encoding="utf-8"))
if __name__=="__main__":unittest.main()
