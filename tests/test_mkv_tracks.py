import os,sys,tempfile,unittest,copy
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'uygulama'));tempfile.tempdir=str(root/'tests')
import _isolation
import MKVIslem as E
from MKVParcaSecimi import manual_plan


def tracks():
    return dict(tracks=[dict(id=0,type='video',codec='AVC',properties={}),dict(id=1,type='audio',codec='AAC',properties=dict(language='tur',audio_channels=2,default_track=True)),dict(id=2,type='audio',codec='AAC',properties=dict(language='eng',audio_channels=2)),dict(id=3,type='subtitles',codec='SRT',properties=dict(language='tur',default_track=True)),dict(id=4,type='subtitles',codec='SRT',properties=dict(language='eng'))],container=dict(type='Matroska'),attachments=[],chapters=[])


class TrackTests(unittest.TestCase):
    def test_select_audio_and_subtitles(self):
        data=tracks();result=manual_plan(data,[2],[3]);self.assertEqual([t['id'] for t in result['audio_kept']],[2]);self.assertEqual([t['id'] for t in result['kept']],[3]);self.assertEqual(result['default_id'],3);self.assertEqual(result['state'],'Hazır')
    def test_last_audio_or_foreign_ids_rejected(self):
        with self.assertRaises(ValueError):manual_plan(tracks(),[],[3])
        with self.assertRaises(ValueError):manual_plan(tracks(),[0],[3])
        with self.assertRaises(ValueError):manual_plan(tracks(),[1],[999])
    def test_no_subtitles_allowed_video_preserved(self):
        data=tracks();result=manual_plan(data,[1],[]);self.assertEqual(result['kept'],[]);self.assertIsNone(result['default_id']);self.assertEqual(data['tracks'][0]['type'],'video')
    def test_verify_selected_audio_checks_language(self):
        data=tracks();plan=manual_plan(data,[2],[3]);output=copy.deepcopy(data);output['tracks']=[t for t in output['tracks'] if t['id'] in (0,2,3)]
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'output.mkv';path.write_bytes(b'mkv')
            with patch.object(E,'inspect',return_value=output):E.verify('mkvmerge',data,path,plan['kept'],3,audio_kept=plan['audio_kept'])
            output['tracks'][1]['properties']['language']='tur'
            with patch.object(E,'inspect',return_value=output):
                with self.assertRaises(RuntimeError):E.verify('mkvmerge',data,path,plan['kept'],3,audio_kept=plan['audio_kept'])
    def test_no_permanent_backup_after_verified_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'source.mkv';path.write_bytes(b'original video');data=tracks();args=[]
            def run(command,*_args):
                args.extend(command);Path(command[command.index('-o')+1]).write_bytes(b'new video');return type('Result',(),dict(returncode=0))()
            with patch.object(E,'inspect',return_value=data),patch.object(E,'verify') as verify,patch.object(E,'run',side_effect=run):
                E.process('mkvmerge',path,data,[data['tracks'][3]],[data['tracks'][4]],3,log_enabled=False,audio_kept=[data['tracks'][2]],keep_backup=False)
            self.assertEqual(path.read_bytes(),b'new video');self.assertFalse(list(Path(tmp).glob('*.backup')));self.assertIn('--audio-tracks',args);self.assertEqual(verify.call_count,2);self.assertTrue(all(c.kwargs['audio_kept'][0]['id']==2 for c in verify.call_args_list))
    def test_failed_final_verification_restores_original_without_deleting_backup_early(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'source.mkv';path.write_bytes(b'original video');data=tracks()
            def run(command,*_args):
                Path(command[command.index('-o')+1]).write_bytes(b'bad output');return type('Result',(),dict(returncode=0))()
            with patch.object(E,'inspect',return_value=data),patch.object(E,'verify',side_effect=[None,RuntimeError('final verification')]),patch.object(E,'run',side_effect=run):
                with self.assertRaises(RuntimeError):E.process('mkvmerge',path,data,[],[],None,log_enabled=False,keep_backup=False)
            self.assertEqual(path.read_bytes(),b'original video');self.assertTrue(list(Path(tmp).glob('*.failed.mkv')))


class EmbeddingTests(unittest.TestCase):
    def test_matching_language_and_ambiguity(self):
        from MKVParcaSecimi import matching_turkish_srt
        with tempfile.TemporaryDirectory() as tmp:
            video=Path(tmp)/'show.mkv';video.write_bytes(b'v')
            bare=video.with_suffix('.srt');bare.write_text('subtitle')
            video.with_suffix('.en.srt').write_text('English')
            self.assertIsNone(matching_turkish_srt(video))
            self.assertEqual(matching_turkish_srt(video,True),bare)
            tur=video.with_suffix('.tr.srt');tur.write_text('Türkçe')
            self.assertEqual(matching_turkish_srt(video),tur)
            with self.assertRaises(ValueError):matching_turkish_srt(video,True)
    def test_embedding_source_change_blocked(self):
        from MKVParcaSecimi import embedding_plan
        with tempfile.TemporaryDirectory() as tmp:
            video=Path(tmp)/'show.mkv';video.write_bytes(b'original')
            subtitle=video.with_suffix('.tr.srt');subtitle.write_text('1\n00:00:00,100 --> 00:00:01,000\nTürkçe\n',encoding='utf8')
            data=tracks();kept,removed,unclear,default=E.plan(data)
            job=dict(path=video,data=data,kept=kept,removed=removed,unclear=unclear,default_id=default,state='Hazır')
            proposal=embedding_plan(job,subtitle);subtitle.write_text('changed',encoding='utf8')
            with patch.object(E,'inspect',return_value=data):
                with self.assertRaises(ValueError):E.process('mkvmerge',video,data,kept,removed,default,log_enabled=False,embed_subtitle=proposal['embed_subtitle'])
            self.assertEqual(video.read_bytes(),b'original')
    def test_existing_embedded_track_not_duplicated(self):
        from MKVParcaSecimi import embedding_plan
        data=tracks();kept=[dict(data['tracks'][3],properties=dict(language='tur',track_name='MediAsist Türkçe'))]
        job=dict(data=data,kept=kept,unclear=[],state='Hazır')
        with self.assertRaises(ValueError):embedding_plan(job,Path('unused.srt'))


class TrackUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import ModernArayuz as UI
        cls.UI=UI;cls.app=UI.W.QApplication.instance() or UI.W.QApplication([]);UI.configure_app(cls.app)
    def test_inline_confirmation_and_clear_preserve_sources(self):
        import ModernModuller as M
        with tempfile.TemporaryDirectory() as tmp,patch.object(self.UI,'PROFILE_FILE',Path(tmp)/'profile.json'),patch.object(M,'BASE',Path(tmp)):
            window=self.UI.MainWindow();window.show();window.navigate('MKV Merkezi');self.app.processEvents()
            path=Path(tmp)/'source.mkv';path.write_bytes(b'original');data=tracks();data['tracks'][4]['properties'].update(forced_track=True,hearing_impaired=True)
            kept,removed,unclear,default=E.plan(data);job=dict(path=path,data=data,kept=kept,removed=removed,unclear=unclear,default_id=default,state='Hazır');window.mkv.show_jobs([job]);page=window.mkv
            with patch.object(self.UI.W.QMessageBox,'exec',side_effect=AssertionError('No modal confirmation')),patch.object(window,'show_plan',side_effect=AssertionError('No separate plan window')),patch.object(window,'run_task') as run:
                page.clean();self.assertIsNotNone(page.confirmation.pending);self.assertTrue(page.confirmation.frame.isVisible());run.assert_not_called()
                text=page.confirmation.details.toPlainText();self.assertIn('Zorunlu gösterim',text);self.assertIn('İşitme engelliler için açıklamalı',text);self.assertNotIn('forced=',text)
                page.confirmation.cancel();self.assertIsNone(page.confirmation.pending);run.assert_not_called()
                page.clean();page.clear_list();page.confirmation.commit();run.assert_not_called()
                self.assertEqual(page.jobs,[]);self.assertEqual(page.grid.rowCount(),0);self.assertEqual(page.track_controller.grid.rowCount(),0);self.assertIsNone(page.confirmation.pending);self.assertEqual(path.read_bytes(),b'original')
            page.show_jobs([job]);window._task=object();page.clear_list();self.assertEqual(len(page.jobs),1);window._task=None
            window.review.reviews=[];window.studio.path=None;window.close();window.deleteLater();self.app.processEvents()

    def test_track_toggles_and_automatic_reset(self):
        import ModernModuller as M
        with tempfile.TemporaryDirectory() as tmp,patch.object(self.UI,'PROFILE_FILE',Path(tmp)/'profile.json'),patch.object(M,'BASE',Path(tmp)):
            window=self.UI.MainWindow();data=tracks();kept,removed,unclear,default=E.plan(data)
            job=dict(path=Path(tmp)/'show.mkv',data=data,kept=kept,removed=removed,unclear=unclear,default_id=default,state='Hazır');window.mkv.show_jobs([job]);controller=window.mkv.track_controller
            self.assertEqual(controller.grid.rowCount(),5)
            controller.grid.item(1,0).setCheckState(self.UI.C.Qt.CheckState.Unchecked)
            self.assertEqual([t['id'] for t in job['audio_kept']],[2])
            controller.grid.item(2,0).setCheckState(self.UI.C.Qt.CheckState.Unchecked)
            self.assertEqual([t['id'] for t in job['audio_kept']],[2])
            controller.automatic();self.assertNotIn('audio_kept',job)
            auto=window.auto_sync
            auto.result=dict(folder=tmp,report=str(Path(tmp)/'report.json'),cancelled=False,rows=[dict(source='s.srt',video='v.mkv',state='İnceleme gerekli',reason='Belirsiz'),dict(source='a.srt',video='b.mkv',state='Kayda uygun',reason='Kontroller uygun')]);auto.refresh()
            self.assertFalse(auto.grid.item(0,0).flags()&self.UI.C.Qt.ItemFlag.ItemIsUserCheckable);self.assertTrue(auto.grid.item(1,0).flags()&self.UI.C.Qt.ItemFlag.ItemIsUserCheckable)
            window.review.reviews=[];window.studio.path=None;window.close();window.deleteLater();self.app.processEvents()

if __name__=='__main__':unittest.main()
