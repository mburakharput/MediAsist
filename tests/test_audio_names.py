import io,os,sys,tempfile,unittest,copy,threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uygulama'));tempfile.tempdir=str(Path(__file__).resolve().parent)
from SesIzAdlari import audio_track_name,audio_name_changes
import MKVIslem as E

class AudioNameTests(unittest.TestCase):
    def test_languages_aliases_and_region(self):
        for code,name in [('eng','İngilizce'),('en-US','İngilizce'),('tur','Türkçe'),('jpn','Japonca'),('ger','Almanca'),('fra','Fransızca')]:
            self.assertIsNone(audio_track_name(dict(id=1,type='audio',properties=dict(language_ietf=code))))
            self.assertEqual(audio_track_name(dict(id=1,type='audio',properties=dict(language_ietf=code,track_name=name))), '')
    def test_unknown_and_subtitles_untouched(self):
        for code in ['und','mul','zxx','','not-a-language']:
            self.assertIsNone(audio_track_name(dict(id=1,type='audio',properties=dict(language=code,track_name='Original'))))
        self.assertIsNone(audio_track_name(dict(id=2,type='subtitles',properties=dict(language='eng',track_name='English'))))
    def test_commentary_and_selected_tracks(self):
        audio=dict(id=1,type='audio',codec='AAC',properties=dict(language='eng',track_name='Director commentary'))
        self.assertIsNone(audio_track_name(audio))
        self.assertEqual(audio_name_changes(dict(tracks=[audio]),[]),{})
        self.assertEqual(audio_name_changes(dict(tracks=[audio])),{})
    def test_turkish_commentary_label_is_not_used_for_sync(self):
        import json
        import OtomatikSenkron as S
        probe=dict(format=dict(duration='1'),streams=[dict(index=1,codec_type='audio',tags=dict(title='İngilizce · Yorum'),disposition=dict(default=1)),dict(index=2,codec_type='audio',tags=dict(title='İngilizce'),disposition={})])
        calls=[];process_args=[]
        class Process:
            def __init__(self,args,*_args,**_kwargs):process_args.append(args);self.stdout=io.BytesIO(b'\0'*960*3);self.returncode=0
            def poll(self):return self.returncode
            def wait(self,*_args,**_kwargs):return self.returncode
            def kill(self):self.returncode=-9
            def terminate(self):self.returncode=-15
        def command(args,*_args):
            calls.append(args)
            if len(calls)==1:return json.dumps(probe).encode()
        with patch.object(S,'tools',return_value=['ffmpeg','ffprobe']),patch.object(S,'command',side_effect=command),patch.object(S.subprocess,'Popen',Process):
            values,_=S.speech_activity(Path('reference.mkv'))
        self.assertIn('-show_format',calls[0])
        self.assertEqual(process_args[0][process_args[0].index('-map')+1],'0:2')
        self.assertEqual(process_args[0][-1],'pipe:1')
        self.assertEqual(len(values),9)

    def test_streaming_decode_cancellation_kills_ffmpeg(self):
        import json
        import OtomatikSenkron as S
        cancel=threading.Event();entered=threading.Event();killed=threading.Event()
        class BlockingPipe:
            def read(self,_size):
                entered.set();killed.wait(2);return b''
            def close(self):pass
        class Process:
            def __init__(self,*_args,**_kwargs):self.stdout=BlockingPipe();self.returncode=None
            def poll(self):return self.returncode
            def kill(self):self.returncode=-9;killed.set()
            def terminate(self):self.kill()
            def wait(self,*_args,**_kwargs):
                killed.wait(2)
                return self.returncode
        probe={'format':{'duration':'1'},'streams':[{'index':2,'codec_type':'audio','disposition':{'default':1}}]}
        with patch.object(S,'tools',return_value=['ffmpeg','ffprobe']), \
             patch.object(S,'command',return_value=json.dumps(probe).encode()), \
             patch.object(S.subprocess,'Popen',Process):
            timer=threading.Timer(.1,cancel.set);timer.start()
            try:
                with self.assertRaises(S.Cancelled):S.speech_activity(Path('cancel.mkv'),cancel)
            finally:timer.cancel()
        self.assertTrue(entered.is_set())
        self.assertTrue(killed.is_set())

    def test_verification_rejects_missing_new_name(self):
        original=dict(id=1,type='audio',codec='AAC',properties=dict(language='eng',track_name='Old',audio_channels=2))
        data=dict(tracks=[original],container=dict(type='Matroska'),attachments=[],chapters=[])
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'out.mkv';output.write_bytes(b'video')
            with patch.object(E,'inspect',return_value=data):
                with self.assertRaises(RuntimeError):E.verify('tool',data,output,[],None,audio_names={1:'İngilizce'})
            actual=copy.deepcopy(data);actual['tracks'][0]['properties']['track_name']='İngilizce'
            with patch.object(E,'inspect',return_value=actual):E.verify('tool',data,output,[],None,audio_names={1:'İngilizce'})

if __name__=='__main__':unittest.main()
