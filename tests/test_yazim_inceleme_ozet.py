"""Review-only adapter tests (no Qt required)."""
import sys, unittest
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
from YazimIncelemeOzet import yazim_bulgulari
from OrtakInceleme import birlestir

class WritingSummaryTests(unittest.TestCase):
    def review(self, decision='Beklet', time='00:00:01,000 --> 00:00:03,000'):
        p=NS(cue=0,category='Şapkalı sözcük',phrase='hala',decision=decision)
        r=NS(cues=[NS(time=time)],proposals=[p])
        r.requires_review=lambda x: x.decision != 'Reddet'
        return r
    def test_candidate(self):
        a=yazim_bulgulari(self.review())
        self.assertEqual((a[0].baslangic_ms,a[0].bitis_ms,a[0].hedef_satirlari),(1000,3000,(0,)))
        self.assertIn('Beklet',a[0].aciklama)
    def test_auto_hidden(self): self.assertEqual(yazim_bulgulari(self.review('Otomatik')),[])
    def test_rejected_hidden_by_existing_policy(self): self.assertEqual(yazim_bulgulari(self.review('Reddet')),[])
    def test_invalid_time_ignored(self): self.assertEqual(yazim_bulgulari(self.review(time='bad')),[])
    def test_no_mutation(self):
        r=self.review(); old=r.proposals[0].decision
        yazim_bulgulari(r); self.assertEqual(r.proposals[0].decision,old)
    def test_combined_filter_type(self):
        a=yazim_bulgulari(self.review()); rows=birlestir(yazim=a)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0].tur,'yazim_uyarisi')
        self.assertEqual(rows[0].kaynak,'Mevcut Türkçe denetimi')
    def test_invalid_record_rejected(self):
        item=NS(baslangic_ms=-1,bitis_ms=2,aciklama='a',hedef_satirlari=(0,),onem='İnceleme')
        with self.assertRaises(ValueError): birlestir(yazim=[item])
if __name__=='__main__': unittest.main()
