"""Opt-in build verification. Never processes the user's archive or starts Word."""
def run():
    import argparse
    import json
    import sys
    import time
    from pathlib import Path
    parser=argparse.ArgumentParser()
    parser.add_argument('--dogrula',type=Path,required=True)
    parser.add_argument('--video',type=Path)
    parser.add_argument('--yalniz-dahili',action='store_true')
    options=parser.parse_args()
    result={'ok':False,'frozen':getattr(sys,'frozen',False)}
    window=None
    import tempfile
    isolated=tempfile.TemporaryDirectory(prefix="MediAsist_dogrulama_",dir=options.dogrula.resolve().parent)
    from unittest.mock import patch
    patches=[]
    try:
        if options.yalniz_dahili:
            import os,shutil
            for guard in [patch.dict(os.environ,{'PATH':str(Path(os.environ.get('SystemRoot','C:/Windows'))/'System32'),'MEDIASIST_BUNDLED_ONLY':'1'}),patch('shutil.which',return_value=None)]:
                guard.start();patches.append(guard)
            result['system_tools_disabled']=True
        from PySide6 import QtWidgets as W
        from ModernArayuz import MainWindow,configure_app,ASSETS,BASE
        from Profiller import metadata,target_for,DEFAULTS
        from ArsivAnalizi import scan_local
        import OnarmaOnizleme
        from IncelemeOturumu import RULESET
        assert len(RULESET)==64
        import pythoncom,pywintypes,win32com.client
        if options.yalniz_dahili:
            for name in ['Dispatch','DispatchEx']:
                guard=patch.object(win32com.client,name,side_effect=AssertionError('Word must not start'));guard.start();patches.append(guard)
        app=W.QApplication.instance() or W.QApplication([]);configure_app(app)
        import ModernArayuz,ModernModuller,UygulamaAyarlari
        for module,name,value in [(ModernArayuz,'BASE',Path(isolated.name)),(ModernArayuz,'PROFILE_FILE',Path(isolated.name)/'profiller.json'),(ModernModuller,'BASE',Path(isolated.name)),(UygulamaAyarlari,'SETTINGS_FILE',Path(isolated.name)/'uygulama.json')]:
            guard=patch.object(module,name,value);guard.start();patches.append(guard)
        window=MainWindow();result['pages']=list(window.pages)
        # Capture the actual bundled Qt rendering, rather than only source-mode UI.
        window.resize(1180,760);window.show();window.navigate('Arşiv Düzenleyici')
        for _ in range(5):app.processEvents()
        window.grab().save(str(options.dogrula.with_suffix('.png')))
        result['qt_style']=app.style().metaObject().className()
        result['header_height']=window.archive.grid.horizontalHeader().height()
        assert result['header_height']>=38,'Tema tablo başlıklarına uygulanmadı'
        from PySide6.QtGui import QPixmap,QImageReader
        result['image_formats']=[bytes(x).decode() for x in QImageReader.supportedImageFormats()]
        for icon in ['check.svg','down.svg']:
            assert not QPixmap(str(ASSETS/'tasarim'/icon)).isNull(),f'SVG simgesi yüklenemedi: {icon}'
        result['theme_rendering']=True
        assert len(window.pages)==5
        assert window.studio_tabs.indexOf(window.pairing)>=0
        from AltyaziEsleme import plan
        assert plan(['Africa.S01E02.mkv'],['Africa.1x02.tr.srt'])[0]['target'].name=='Africa.S01E02.tr.srt'
        result['subtitle_pairing']=True
        from OtomatikSenkron import tools as sync_tools,mask,assess,speech_activity,encode,read_srt
        import numpy as np
        sync_tools();assert window.studio_tabs.indexOf(window.auto_sync)>=0
        rng=np.random.default_rng(45);cues=[];t=4000
        for i in range(100):
            t+=int(rng.integers(1500,5000));end=t+int(rng.integers(1000,2500));cues.append(dict(start=t,end=end,text='Doğrulama'));t=end
        speech=mask(cues,round((t/1000+10)*100))
        shifted=[dict(c,start=c['start']+4000,end=c['end']+4000) for c in cues]
        sync_result=assess(shifted,speech)
        assert sync_result['state']=='Kayda uygun',sync_result
        assert abs(sync_result['offset']+4)<.1
        result['auto_sync_alignment']=True
        # Exercise actual FFmpeg decoding and packaged WebRTC native module.
        import wave
        wav=Path(isolated.name)/'silence.wav'
        with wave.open(str(wav),'wb') as audio:
            audio.setnchannels(1);audio.setsampwidth(2);audio.setframerate(16000);audio.writeframes(b'\0'*32000)
        with patch('tempfile.tempdir',isolated.name):
            silence,_=speech_activity(wav)
        assert not np.any(silence)
        result['auto_sync_audio']=True
        from MKVParcaSecimi import manual_plan,embedding_plan,matching_turkish_srt
        sample_data=dict(tracks=[dict(id=0,type='video',codec='AVC',properties={}),dict(id=1,type='audio',codec='AAC',properties={})])
        manual=manual_plan(sample_data,[1],[]);assert manual['audio_kept'][0]['id']==1
        sample_video=Path(isolated.name)/'Demo.mkv';sample_video.write_bytes(b'generated payload')
        sample_srt=sample_video.with_suffix('.tr.srt');sample_srt.write_bytes(encode([dict(start=100,end=1000,text='Türkçe')]))
        assert matching_turkish_srt(sample_video)==sample_srt
        embedding=embedding_plan(dict(data=sample_data,state='Hazır',kept=[],unclear=[]),sample_srt)
        assert embedding['state']=='Hazır' and embedding['embed_subtitle']['hash']
        assert window.mkv.track_controller.grid.columnCount()==6
        result['mkv_manual_tracks']=True;result['mkv_turkish_embedding']=True
        from SesIzAdlari import audio_track_name
        assert audio_track_name(dict(type='audio',properties=dict(language='eng')))=='İngilizce'
        assert audio_track_name(dict(type='audio',properties=dict(language='und'))) is None
        result['audio_track_names']=True
        window.mkv.show_jobs([dict(path=sample_video,data=sample_data,state='Hazır',kept=[],removed=[],unclear=[],default_id=None)])
        window.mkv.clean();assert window.mkv.confirmation.pending
        assert window.mkv.confirmation.apply_button.text()=='Onayla ve başlat'
        window.mkv.confirmation.cancel();window.mkv.clear_list()
        assert not window.mkv.jobs and sample_video.exists()
        result['mkv_inline_confirmation']=True;result['mkv_clear_list']=True
        from PosterEkrani import PosterDialog
        from PosterMotoru import icon_bytes
        import win32crypt
        poster_dialog=PosterDialog(window.archive,[])
        assert poster_dialog.kind.count()==2
        poster_dialog.close()
        result['poster_icons']=True
        from UygulamaAyarlari import apply_theme
        current_theme=window.preferences['theme']
        apply_theme('Koyu');assert app.property('mediasist_theme')=='Koyu'
        apply_theme(current_theme)
        assert window.minimumWidth()<=960
        result['settings_theme']=True
        for name in ['MediAsist-logo.png','MediAsist.ico','check.svg','down.svg']:
            assert (ASSETS/'tasarim'/name).is_file(),name
        assert not window.windowIcon().isNull()
        result['application_icon']=True
        data=metadata(Path('Africa.2013.E01.Kalahari.720p.10bit.BluRay.2CH.x265-budgetbits.mkv'),'Dizi')
        target=target_for(Path('video.mkv'),data,dict(DEFAULTS['Dizi'],folder='Klasörleme yok'),'Dizi')
        assert 'S01E01' in target.name and '2CH.x265.HEVC-budgetbits' in target.name
        result.update(resources=str(ASSETS),state_root=str(BASE),sample_name=target.name,word_bridge=True,review_rules=True)
        import tempfile
        with tempfile.TemporaryDirectory(dir=isolated.name) as directory:
            inventory=scan_local(directory)
            assert inventory['video_count']==0 and inventory['groups']==[]
        result['archive_analysis']=True
        import zipfile
        from IceriAktarma import discover
        sample_zip=Path(isolated.name)/'test.zip'
        with zipfile.ZipFile(sample_zip,'w') as archive:
            archive.writestr('Example.S01E01.mkv',b'generated verification payload')
            archive.writestr('Example.S01E01.tr.srt','1\n00:00:01,000 --> 00:00:02,000\nMerhaba.\n')
        imported=discover([sample_zip],staging=Path(isolated.name)/'staging')
        assert len(imported['paths'])==2 and sample_zip.is_file()
        result['zip_import']=True
        from RarArsiv import extract_rar
        _,rar_files=extract_rar((ASSETS/'verification'/'single.rar') if getattr(sys,'frozen',False) else (Path(__file__).resolve().parents[1]/'tests'/'fixtures'/'rar'/'single.rar'),Path(isolated.name)/'rar_staging')
        assert len(rar_files)==2
        assert next(p for p in rar_files if p.suffix=='.mkv').read_bytes()==b'generated media payload '*2048
        result['rar_import']=True
        if options.yalniz_dahili:
            from BilesenYollari import find_tool,bundled_path,BUNDLED_ROOT
            from OtomatikSenkron import command,digest
            import hashlib
            manifest=json.loads((BUNDLED_ROOT/'bilesenler.json').read_text(encoding='utf8'))
            for relative,expected in manifest['files'].items():
                actual=BUNDLED_ROOT/relative
                assert actual.is_file() and hashlib.sha256(actual.read_bytes()).hexdigest()==expected,relative
            versions={}
            for name in ['ffmpeg','ffprobe','mkvmerge','mkvpropedit','mkvextract','7z']:
                executable=find_tool(name)
                assert executable and Path(executable)==bundled_path(name),name
                args=['-version'] if name.startswith('ff') else ['i'] if name=='7z' else ['--version']
                text=command([executable,*args],timeout=30).decode('utf8','replace')
                versions[name]=next(line for line in text.splitlines() if line.strip())
            result['bundled_versions']=versions;result['bundled_integrity']=True
            local_srt=Path(isolated.name)/'yerel.srt'
            local_srt.write_text('1\n00:00:01,000 --> 00:00:04,000\nBu aciz bir örnektir.\n',encoding='utf8')
            review=OnarmaOnizleme.Review.load(local_srt)
            assert any('âciz' in proposal.choices for proposal in review.proposals)
            result['word_free_review']=True
            # Real mux, Turkish embed, extraction, naming and title editing.
            demo=Path(isolated.name)/'bagimsiz.mkv'
            command([find_tool('ffmpeg'),'-nostdin','-v','error','-f','lavfi','-i','color=c=black:s=160x90:r=5:d=2','-f','lavfi','-i','sine=frequency=440:duration=2','-map','0:v','-map','1:a','-metadata:s:a:0','language=eng','-c:v','libx264','-preset','ultrafast','-c:a','aac',demo])
            external=demo.with_suffix('.tr.srt');external.write_bytes(encode([dict(start=100,end=1500,text='Türkçe: çığ, şüphe.')]))
            import MKVIslem as engine
            from IslemUyarlari import install_mkv_rules
            from MKVParcaSecimi import embedding_plan
            install_mkv_rules();tool=find_tool('mkvmerge');data=engine.inspect(tool,demo)
            kept,removed,unclear,default=engine.plan(data)
            proposal=embedding_plan(dict(data=data,kept=kept,unclear=unclear,state='Hazır'),external)
            engine.process(tool,demo,data,kept,removed,default,log_enabled=False,keep_backup=False,embed_subtitle=proposal['embed_subtitle'],normalize_audio_names=True)
            output=engine.inspect(tool,demo);subs=[t for t in output['tracks'] if t['type']=='subtitles']
            assert len(subs)==1 and engine.language(subs[0])=='tr' and subs[0]['properties']['default_track']
            assert next(t for t in output['tracks'] if t['type']=='audio')['properties']['track_name']=='İngilizce'
            extracted=Path(isolated.name)/'extract.srt';command([find_tool('mkvextract'),demo,'tracks',f"{subs[0]['id']}:{extracted}"])
            assert read_srt(extracted)[1][0]['text']=='Türkçe: çığ, şüphe.'
            from IcBaslik import esitle
            assert esitle(demo,log_enabled=False).startswith('İç başlık eşitlendi')
            result['standalone_mkv_workflow']=True

        if options.video:
            from VideoOnizleme import VideoPanel
            panel=VideoPanel(window.studio);window.studio.preview_split.addWidget(panel);window.studio.video_panel=panel
            panel.audio.setMuted(True);panel.load_path(options.video);panel.player.play()
            deadline=time.monotonic()+12
            while panel.surface.frame.isNull() and time.monotonic()<deadline:
                app.processEvents();time.sleep(.01)
            assert not panel.surface.frame.isNull(),panel.message.text()
            result['video_frame']=True;panel.release()
        result['ok']=True
    except Exception as exc:
        result['error']=str(exc)
    finally:
        if window is not None:
            window.close();window.deleteLater()
        for guard in reversed(patches):guard.stop()
        isolated.cleanup()
        with options.dogrula.open('x',encoding='utf8') as report:json.dump(result,report,ensure_ascii=False,indent=2)
    return 0 if result['ok'] else 1

