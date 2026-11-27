"""Kaynak metni değiştirmeyen, yanlış kesinlikten kaçınan inceleme adayları."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
from AltyaziKarsilastirma import karsilastir
from EksikCeviriAnalizi import adaylari_bul


def cue(a, b, t='metin'):
    return {'start': a, 'end': b, 'text': t}


class EksikCeviriAnaliziTests(unittest.TestCase):
    def test_eksik_kaynak_araligi_adaydir(self):
        rows = karsilastir([cue(1000, 3000), cue(6000, 8000)], [cue(1000, 3000)])
        found = adaylari_bul(rows)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].tur, 'olasi_eksik_ceviri')
        self.assertEqual(found[0].as_dict()['kaynak_satirlari'], [2])

    def test_fazla_hedef_satiri_eksik_ceviri_degil(self):
        rows = karsilastir([cue(1000, 3000)], [cue(1000, 3000), cue(6000, 7000)])
        self.assertEqual(adaylari_bul(rows), [])

    def test_birebir_eslesme_aday_degil(self):
        self.assertEqual(adaylari_bul(karsilastir([cue(0, 2000)], [cue(0, 2000)])), [])

    def test_kisa_aralik_filtrelenir(self):
        rows = karsilastir([cue(0, 300)], [])
        self.assertEqual(adaylari_bul(rows), [])
        self.assertEqual(len(adaylari_bul(rows, en_az_sure_ms=0)), 1)

    def test_belirsiz_ayri_sinif(self):
        rows = karsilastir([cue(1000, 2800), cue(2900, 4700)],
                            [cue(1200, 3700), cue(3600, 4900)])
        found = adaylari_bul(rows)
        self.assertEqual(found[0].tur, 'eslesme_belirsiz')
        self.assertEqual(adaylari_bul(rows, belirsizleri_dahil_et=False), [])

    def test_kayma_uygulaninca_sahte_aday_kalkar(self):
        a, b = [cue(5000, 7000)], [cue(2000, 4000)]
        self.assertEqual(len(adaylari_bul(karsilastir(a, b))), 1)
        self.assertEqual(adaylari_bul(karsilastir(a, b, kayma_ms=3000)), [])

    def test_veri_degismez(self):
        a, b = [cue(1000, 3000)], []
        original = copy.deepcopy((a, b))
        adaylari_bul(karsilastir(a, b))
        self.assertEqual((a, b), original)

    def test_bos_ve_gecersiz_parametre(self):
        self.assertEqual(adaylari_bul([]), [])
        with self.assertRaises(ValueError):
            adaylari_bul([], en_az_sure_ms=-1)
        with self.assertRaises(TypeError):
            adaylari_bul([object()])


if __name__ == '__main__':
    unittest.main()
