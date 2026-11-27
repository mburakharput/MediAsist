"""Faz 3 saf veri ve güvenli düzeltme akışının regresyon testleri."""
import copy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
from AltyaziKaliteRaporu import kalite_bulgulari
from KaliteIncelemeAkisi import (DURUMLAR, ONEMLER, kaynak_parmak_izi,
                                bulgu_anahtari, kalite_onerisi)
from OrtakInceleme import birlestir


def cue(start, end, text='Örnek altyazı'):
    return {'start': start, 'end': end, 'text': text}


class Faz3TamKaliteTests(unittest.TestCase):
    def test_fingerprint_stable_when_unchanged(self):
        cues = [cue(1000, 3000)]
        self.assertEqual(kaynak_parmak_izi('a.srt', cues),
                         kaynak_parmak_izi('a.srt', copy.deepcopy(cues)))

    def test_fingerprint_changes_when_text_or_time_changes(self):
        base = [cue(1000, 3000)]
        text = copy.deepcopy(base); text[0]['text'] = 'Değişik'
        time = copy.deepcopy(base); time[0]['start'] = 1100
        self.assertNotEqual(kaynak_parmak_izi('a.srt', base), kaynak_parmak_izi('a.srt', text))
        self.assertNotEqual(kaynak_parmak_izi('a.srt', base), kaynak_parmak_izi('a.srt', time))
        self.assertNotEqual(kaynak_parmak_izi('a.srt', base), kaynak_parmak_izi('b.srt', base))

    def test_unsafe_cues_rejected(self):
        with self.assertRaises(ValueError):
            kaynak_parmak_izi('a.srt', [cue(-1, 4000)])

    def test_finding_key_separates_types_and_rows(self):
        a = NS(tur='Uzun satır', baslangic_ms=1000, bitis_ms=2000,
               hedef_satirlari=(0,), aciklama='uzun')
        b = NS(**dict(vars(a), tur='Hızlı okuma'))
        c = NS(**dict(vars(a), hedef_satirlari=(1,)))
        self.assertNotEqual(bulgu_anahtari(a), bulgu_anahtari(b))
        self.assertNotEqual(bulgu_anahtari(a), bulgu_anahtari(c))

    def test_no_fix_for_subjective_warnings(self):
        cues = [cue(1000, 1100, 'A' * 60)]
        findings = kalite_bulgulari(cues)
        self.assertTrue(findings)
        for finding in findings:
            self.assertIsNone(kalite_onerisi(cues, finding))

    def test_safe_overlap_suggestion_requires_confirmation(self):
        cues = [cue(1000, 3200, 'İlk'), cue(3150, 5300, 'İkinci')]
        before = copy.deepcopy(cues)
        overlap = next(x for x in kalite_bulgulari(cues) if x.tur == 'Zaman çakışması'
                       and x.hedef_satirlari == (0,))
        suggestion = kalite_onerisi(cues, overlap)
        self.assertIsNotNone(suggestion)
        self.assertIn(0, suggestion.degisen_satirlar)
        self.assertEqual(cues, before)
        self.assertNotEqual(suggestion.sonrasinda, before)

    def test_complex_overlap_not_auto_fixed(self):
        cues = [cue(1000, 5000, 'İlk'), cue(2000, 2500, 'İkinci')]
        findings = kalite_bulgulari(cues)
        self.assertTrue(any(x.tur == 'Zaman çakışması' for x in findings))
        self.assertTrue(all(kalite_onerisi(cues, x) is None for x in findings))

    def test_merged_quality_keeps_real_kind_and_severity(self):
        cues = [cue(1000, 1100, 'A' * 50)]
        findings = kalite_bulgulari(cues)
        rows = birlestir(kalite=findings)
        self.assertEqual(len(rows), len(findings))
        self.assertEqual({x.kalite_turu for x in rows}, {x.tur for x in findings})
        self.assertTrue(all(x.onem in ONEMLER for x in rows))
        self.assertTrue(all(x.inceleme_durumu in DURUMLAR for x in rows))

    def test_finding_key_matches_merged_record(self):
        finding = kalite_bulgulari([cue(1000, 1100, 'A' * 50)])[0]
        row = birlestir(kalite=[finding])[0]
        reconstructed = NS(tur=row.kalite_turu, baslangic_ms=row.baslangic_ms,
                           bitis_ms=row.bitis_ms, hedef_satirlari=row.hedef_satirlari,
                           aciklama=row.aciklama)
        self.assertEqual(bulgu_anahtari(finding), bulgu_anahtari(reconstructed))

    def test_does_not_modify_source_even_on_repeated_calls(self):
        original = [cue(1000, 3200, 'A'), cue(3150, 5300, 'B')]
        before = copy.deepcopy(original)
        for finding in kalite_bulgulari(original):
            kalite_onerisi(original, finding)
        self.assertEqual(original, before)


if __name__ == '__main__':
    unittest.main()
