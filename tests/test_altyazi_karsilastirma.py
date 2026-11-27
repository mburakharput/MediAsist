"""Yeni karşılaştırma çekirdeğinin salt okunur ve belirsizlik regresyonları."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
from AltyaziKarsilastirma import karsilastir


def cue(a, b, text='x'):
    return {'start': a, 'end': b, 'text': text}


class KarsilastirmaTests(unittest.TestCase):
    def test_birebir(self):
        rows = karsilastir([cue(1000, 3000)], [cue(1100, 2900)])
        self.assertEqual((rows[0].durum, rows[0].guven), ('eslesti', 'yuksek'))
        self.assertEqual(rows[0].as_dict()['kaynak_satirlari'], [1])

    def test_bir_kaynak_iki_hedef(self):
        rows = karsilastir([cue(1000, 5100)], [cue(1000, 2950), cue(3050, 5050)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].hedef, (0, 1))
        self.assertEqual(rows[0].durum, 'eslesti')

    def test_iki_kaynak_bir_hedef(self):
        rows = karsilastir([cue(1000, 2900), cue(3100, 5000)], [cue(1000, 5000)])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].kaynak, (0, 1))

    def test_eksik_ve_fazla(self):
        rows = karsilastir([cue(1000, 2000), cue(5000, 6000)],
                            [cue(1000, 2000), cue(8000, 9000)])
        self.assertEqual([x.durum for x in rows], ['eslesti', 'kaynak_eksik', 'hedef_fazla'])

    def test_kayma_manuel(self):
        source, target = [cue(5000, 7000)], [cue(2000, 4000)]
        self.assertNotEqual(karsilastir(source, target)[0].durum, 'eslesti')
        self.assertEqual(karsilastir(source, target, kayma_ms=3000)[0].durum, 'eslesti')

    def test_fps_olcegi(self):
        rows = karsilastir([cue(24000, 26000)], [cue(25000, 27000)], olcek=24/25)
        self.assertEqual(rows[0].durum, 'eslesti')

    def test_coktan_coga_belirsiz(self):
        rows = karsilastir([cue(1000, 2800), cue(2900, 4700)],
                            [cue(1200, 3700), cue(3600, 4900)])
        self.assertEqual(rows[0].durum, 'belirsiz')

    def test_kisa_temas_eslesmez(self):
        rows = karsilastir([cue(1000, 4000)], [cue(3950, 6000)])
        self.assertEqual([x.durum for x in rows], ['kaynak_eksik', 'hedef_fazla'])

    def test_salt_okunur(self):
        a, b = [cue(1000, 4000)], [cue(1000, 4000)]
        before = copy.deepcopy((a, b))
        karsilastir(a, b)
        self.assertEqual((a, b), before)

    def test_gecersiz_sira(self):
        with self.assertRaises(ValueError):
            karsilastir([cue(2000, 3000), cue(1000, 1800)], [])

    def test_bos_dosyalar(self):
        self.assertEqual(karsilastir([], []), [])


if __name__ == '__main__':
    unittest.main()
