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
        result['ui_scale']=getattr(window,'_reference_scale',1.0)
        result['required_header_height']=round(38*result['ui_scale'])
        assert result['qt_style']=='QStyleSheetStyle','Uygulama teması yüklenmedi'
        assert result['header_height']>=result['required_header_height'],'Tema tablo başlıklarına uygulanmadı'
        from PySide6.QtGui import QPixmap,QImageReader
        result['image_formats']=[bytes(x).decode() for x in QImageReader.supportedImageFormats()]
        for icon in ['check.svg','down.svg']:
            assert not QPixmap(str(ASSETS/'tasarim'/icon)).isNull(),f'SVG simgesi yüklenemedi: {icon}'
        result['theme_rendering']=True
        with patch.object(W.QDialog,'exec',side_effect=AssertionError('Ayarlar ve Bileşenler ayrı pencere açmamalı')):
            for name,open_page in [('Ayarlar',window.show_settings),('Bileşenler',window.show_installation_status)]:
                open_page();assert window.stack.currentWidget()==window.aux_wrappers[name]
                for _ in range(3):app.processEvents()
                window.grab().save(str(options.dogrula.with_name(options.dogrula.stem+'-'+name+'.png')))
        window.return_to_workspace();assert window.current_menu=='Arşiv Düzenleyici'
        assert window.naming.command_buttons['Analiz et'].text()=='Bölüm ve teknik bilgileri bul'
        result['inline_utility_pages']=True

        assert set(window.pages)=={'İsimlendirme','Arşiv Düzenleyici','Altyazı Stüdyosu','MKV Merkezi','İşlem Merkezi','Kurtarma Merkezi'}
        assert window.studio_tabs.indexOf(window.pairing)>=0
        from AltyaziEsleme import plan
        assert plan(['Africa.S01E02.mkv'],['Africa.1x02.tr.srt'])[0]['target'].name=='Africa.S01E02.tr.srt'
        result['subtitle_pairing']=True
        from KolayAdlandirici import episode_title
        def alias_fixture(url):
            if '/search/' in url:return [dict(show=dict(id=103,name='Law & Order: Special Victims Unit',premiered='1999-09-20'))]
            assert '/shows/103/episodebynumber?season=28&number=3' in url
            return dict(name='Anonymity')
        with patch('KolayAdlandirici.fetch_tvmaze',side_effect=alias_fixture):
            assert episode_title('Law.and.Order.SVU',28,3)=='Anonymity'
        result['series_alias_lookup']=True
        from EksikBolumEkrani import MissingSourcePage
        from EksikBolumKaynaklari import run_search
        import threading
        missing_row=dict(kind='Dizi',match_status='Eşleşti',title='Law and Order SVU',year='',missing=[(28,3)],sample_release='Law.and.Order.SVU.S28E02.720p.10bit.WEBRip.2CH.x265-PSA')
        finder=MissingSourcePage(window,[missing_row],window.return_to_workspace)
        window.show_auxiliary('Eksik bölüm arama',finder)
        class ExampleSource:
            def get(self,url,cancel):
                return dict(url=url,html='<p><strong>Law.and.Order.SVU.S28E03.720p.10bit.WEBRip.2CH.x265-PSA</strong><a href="https://uploady.io/example">UPLOADY</a></p>')
        found=run_search(finder.jobs,threading.Event(),lambda s:None,client=ExampleSource(),include_packs=False)
        assert len(found['items'][0]['results'])==1
        finder.add_result(finder.jobs[0],found['items'][0]['results'][0])
        for _ in range(3):app.processEvents()
        window.grab().save(str(options.dogrula.with_name(options.dogrula.stem+'-eksik-arama.png')))
        assert finder.results.rowCount()==1
        window.return_to_workspace();result['missing_episode_source_search']=True
        from DosyaButunlugu import scan as integrity_scan,write_manifest,read_manifest
        integrity_root=Path(isolated.name)/'butunluk';integrity_root.mkdir()
        (integrity_root/'video.mkv').write_bytes(b'fixture-media')
        (integrity_root/'farkli-ad.mkv').write_bytes(b'fixture-media')
        fingerprint=integrity_scan(integrity_root,'snapshot');reference=Path(isolated.name)/'kontrol.json';write_manifest(reference,fingerprint)
        assert integrity_scan(integrity_root)['groups']==1
        (integrity_root/'video.mkv').write_bytes(b'changed-media')
        comparison=integrity_scan(integrity_root,'compare',baseline=read_manifest(reference))
        assert any(r['status']=='Değişmiş' for r in comparison['rows'])
        window.archive.open_integrity()
        from DosyaButunluguEkrani import IntegrityPage
        integrity_page=window.findChild(IntegrityPage);assert integrity_page is not None
        integrity_page.set_folder(integrity_root);integrity_page.show_result(comparison,'compare')
        app.processEvents();window.grab().save(str(options.dogrula.with_name(options.dogrula.stem+'-butunluk.png')))
        assert integrity_page.grid.rowCount()==2
        window.return_to_workspace();result['archive_integrity']=True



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
        assert audio_track_name(dict(type='audio',properties=dict(language='eng'))) is None
        assert audio_track_name(dict(type='audio',properties=dict(language='und'))) is None
        result['language_tag_policy']=True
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
            from SesIzAdlari import is_embedded
            assert not subs[0]['properties'].get('track_name') and is_embedded(subs[0])
            try:embedding_plan(dict(data=output,kept=subs,state='Hazır'),external)
            except ValueError:pass
            else:raise AssertionError('Yinelenen gömme engellenmedi')
            assert next(t for t in output['tracks'] if t['type']=='audio')['properties'].get('track_name','')==''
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

