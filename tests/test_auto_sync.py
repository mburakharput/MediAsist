import os,sys,tempfile,unittest,threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'))
tempfile.tempdir=str(Path(__file__).resolve().parent)
import numpy as np
import OtomatikSenkron as S
from AltyaziMotoru import read_srt


def fixture():
    rng=np.random.default_rng(452);cues=[];start=5000
    for i in range(120):
        start+=int(rng.integers(1400,6000));duration=int(rng.integers(900,2600))
        cues.append(dict(start=start,end=start+duration,text=f'Satır {i+1}'));start+=duration
    return cues,S.mask(cues,round((cues[-1]['end']/1000+10)*S.RATE))


class AlignmentTests(unittest.TestCase):
    def test_known_shift_and_text_preserved(self):
        cues,speech=fixture();shifted=[dict(c,start=c['start']+6000,end=c['end']+6000) for c in cues]
        result=S.assess(shifted,speech)
        self.assertEqual(result['state'],'Kayda uygun',result)
        self.assertAlmostEqual(result['offset'],-6,places=1)
        self.assertEqual(result['cues'],cues)
    def test_frame_rate_drift(self):
        cues,speech=fixture();wrong=[dict(c,start=round(c['start']*25/24+2000),end=round(c['end']*25/24+2000)) for c in cues]
        result=S.assess(wrong,speech)
        self.assertEqual(result['state'],'Kayda uygun',result)
        self.assertAlmostEqual(result['scale'],24/25,places=4)
        self.assertLess(max(abs(a['start']-b['start']) for a,b in zip(cues,result['cues'])),30)
    def test_already_aligned(self):
        cues,speech=fixture();self.assertEqual(S.assess(cues,speech)['state'],'Uyumlu görünüyor')
    def test_wrong_episode_and_silent_audio_rejected(self):
        cues,speech=fixture();rng=np.random.default_rng(12)
        wrong=np.repeat(rng.integers(0,2,len(speech)//100+1),100)[:len(speech)]
        self.assertEqual(S.assess(cues,wrong)['state'],'İnceleme gerekli')
        self.assertEqual(S.assess(cues,np.zeros(len(speech),dtype=bool))['state'],'İnceleme gerekli')
    def test_cut_midway_requires_review(self):
        cues,speech=fixture();wrong=[dict(c,start=c['start']+(5000 if i>60 else 0),end=c['end']+(5000 if i>60 else 0)) for i,c in enumerate(cues)]
        self.assertEqual(S.assess(wrong,speech)['state'],'İnceleme gerekli')
    def test_sparse_and_negative_output_rejected(self):
        cues,speech=fixture();self.assertEqual(S.assess(cues[:20],speech)['state'],'İnceleme gerekli')
        extra=[dict(start=0,end=100,text='İlk satır')]+[dict(c,start=c['start']+6000,end=c['end']+6000) for c in cues]
        self.assertEqual(S.assess(extra,speech)['state'],'İnceleme gerekli')
    def test_cancel(self):
        cues,speech=fixture();cancel=threading.Event();cancel.set()
        with self.assertRaises(S.Cancelled):S.assess(cues,speech,cancel)


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.video=self.root/'Show.S01E01.mkv';self.video.write_bytes(b'video')
        self.sub=self.root/'Show.S01E01.tr.srt';self.raw=S.encode([dict(start=1000,end=2000,text='Türkçe metin')]);self.sub.write_bytes(self.raw)
        self.candidate=self.root/'candidate.srt';data=S.encode([dict(start=2000,end=3000,text='Türkçe metin')]);self.candidate.write_bytes(data)
        self.row=dict(source=str(self.sub),video=str(self.video),state='Kayda uygun',source_hash=S.digest(self.raw),video_identity=S.identity(self.video),candidate=str(self.candidate),candidate_hash=S.digest(data))
    def tearDown(self):self.temp.cleanup()
    def test_exclusive_new_file_and_originals_preserved(self):
        collision=self.sub.with_name(self.sub.stem+'.MediAsist.senkron.v1.srt');collision.write_bytes(b'existing')
        result=S.publish([self.row],report_path=self.root/'report.json')
        self.assertTrue(result[0]['ok']);self.assertTrue(result[0]['output'].endswith('v2.srt'))
        self.assertEqual(self.sub.read_bytes(),self.raw);self.assertEqual(collision.read_bytes(),b'existing');self.assertEqual(self.video.read_bytes(),b'video')
        self.assertTrue((self.root/'report.json').is_file())
    def test_source_video_candidate_changes_block_publication(self):
        for path in [self.sub,self.video,self.candidate]:
            raw=path.read_bytes();path.write_bytes(raw+b'changed');self.assertFalse(S.publish([dict(self.row)])[0]['ok']);path.write_bytes(raw)
            self.row['video_identity']=S.identity(self.video)
    def test_low_quality_and_cancel_never_publish(self):
        row=dict(self.row,state='İnceleme gerekli');self.assertFalse(S.publish([row])[0]['ok'])
        cancel=threading.Event();cancel.set();self.assertEqual(S.publish([self.row],cancel),[])
        self.assertFalse(list(self.root.glob('*.MediAsist.*')))
    def test_inventory_ambiguity_and_generated_exclusion(self):
        other=self.root/'Show.S01E01.mp4';other.write_bytes(b'video2')
        self.sub.with_name(self.sub.stem+'.MediAsist.senkron.v1.srt').write_bytes(self.raw)
        rows=S.inventory(self.root);matched=[r for r in rows if r['source']==str(self.sub)]
        self.assertFalse(matched[0]['video']);self.assertFalse(any('.MediAsist.' in r['source'] for r in rows))
    def test_analysis_and_audio_reused_per_video(self):
        sub2=self.root/'Show.S01E01.en.srt';sub2.write_bytes(self.raw)
        good=dict(state='Kayda uygun',reason='test',cues=[dict(start=2000,end=3000,text='Türkçe metin')])
        with patch.object(S,'tools'),patch.object(S,'speech_activity',return_value=(np.ones(1000),'audio')) as audio,patch.object(S,'assess',side_effect=lambda *args:dict(good)):
            result=S.analyze(self.root,self.root/'reports')
        self.assertEqual(audio.call_count,1);self.assertEqual(sum(r['state']=='Kayda uygun' for r in result['rows']),2)
        self.assertEqual(self.sub.read_bytes(),self.raw)
    def test_owned_process_cancellation(self):
        cancel=threading.Event();timer=threading.Timer(.3,cancel.set);timer.start()
        try:
            with self.assertRaises(S.Cancelled):S.command([sys.executable,'-c','import time;time.sleep(30)'],cancel)
        finally:timer.cancel()

if __name__=='__main__':unittest.main()
