"""FPS/kurgu erken uyarıları salt okunur ve muhafazakâr kalır."""
import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uygulama'))
from KurguFpsOnKontrol import zaman_tabani_uyarilari


def rows(count=16):
    return [{'start': 120000+i*14000, 'end': 122300+i*14000, 'text': str(i)}
            for i in range(count)]


class KurguFpsOnKontrolTests(unittest.TestCase):
    def test_fps_25_24(self):
        a = rows()
        b = [{'start': round(x['start']*24/25), 'end': round(x['end']*24/25), 'text': x['text']} for x in a]
        out = zaman_tabani_uyarilari(a,b)
        self.assertEqual([w.tur for w in out], ['fps_suphesi'])
        self.assertAlmostEqual(out[0].onerilen_olcek,25/24)

    def test_fps_farki_uygulanmis(self):
        a=rows()
        b=[{'start':round(x['start']*24/25),'end':round(x['end']*24/25),'text':x['text']} for x in a]
        self.assertEqual(zaman_tabani_uyarilari(a,b,mevcut_olcek=25/24), [])

    def test_dogru_eslesme(self):
        self.assertEqual(zaman_tabani_uyarilari(rows(),rows()), [])

    def test_kesilmis_sahne_uyarisi(self):
        a=rows()
        b=[dict(x) for x in a]
        for x in b[len(b)//2:]:
            x['start'] -= 4000
            x['end'] -= 4000
        out=zaman_tabani_uyarilari(a,b)
        self.assertEqual([w.tur for w in out], ['farkli_kurgu_suphesi'])

    def test_farkli_satir_sayisi_uyari_yok(self):
        self.assertEqual(zaman_tabani_uyarilari(rows(16),rows(10)), [])

    def test_yetersiz_sayi_uyari_yok(self):
        self.assertEqual(zaman_tabani_uyarilari(rows(3),rows(3)), [])

    def test_salt_okunur(self):
        a,b=rows(),rows()
        originals=copy.deepcopy((a,b))
        zaman_tabani_uyarilari(a,b)
        self.assertEqual((a,b),originals)

    def test_gecersiz_olcek(self):
        with self.assertRaises(ValueError):
            zaman_tabani_uyarilari(rows(),rows(),mevcut_olcek=float('nan'))


if __name__=='__main__':
    unittest.main()
