"""Faz 2 zaman kayması ön kontrolü: sahte eksik çevirileri azaltma."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
from SenkronizasyonOnKontrol import olasi_sabit_kayma


def rows(delta=0):
    return [{'start': i * 4500 + 10000 + delta,
             'end': i * 4500 + 11800 + delta, 'text': str(i)} for i in range(9)]


class SenkronizasyonOnKontrolTests(unittest.TestCase):
    def test_sabit_kayma_uyarisi(self):
        result = olasi_sabit_kayma(rows(), rows(-3000))
        self.assertIsNotNone(result)
        self.assertEqual(result.kayma_ms, 3000)
        self.assertGreaterEqual(result.onerilen_eslesen, 6)

    def test_dogru_zamanlanmis_uyari_yok(self):
        self.assertIsNone(olasi_sabit_kayma(rows(), rows()))

    def test_kullanici_zaten_kaymayi_uyguladi(self):
        self.assertIsNone(olasi_sabit_kayma(rows(), rows(-3000), mevcut_kayma_ms=3000))

    def test_yetersiz_kanit_uyari_yok(self):
        self.assertIsNone(olasi_sabit_kayma(rows()[:2], rows(-3000)[:2]))

    def test_farkli_sureler_uyari_yok(self):
        b = rows(-3000)
        for item in b:
            item['end'] += 900
        self.assertIsNone(olasi_sabit_kayma(rows(), b))

    def test_salt_okunur(self):
        a,b = rows(),rows(-4000)
        before=copy.deepcopy((a,b))
        olasi_sabit_kayma(a,b)
        self.assertEqual((a,b),before)

    def test_gecersiz_parametre(self):
        with self.assertRaises(ValueError):
            olasi_sabit_kayma(rows(),rows(),mevcut_kayma_ms=True)


if __name__ == '__main__':
    unittest.main()
