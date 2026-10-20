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
    options=parser.parse_args()
    result={'ok':False,'frozen':getattr(sys,'frozen',False)}
    window=None
    try:
        from PySide6 import QtWidgets as W
        from ModernArayuz import MainWindow,configure_app,ASSETS,BASE
        from Profiller import metadata,target_for,DEFAULTS
        import OnarmaOnizleme
        from IncelemeOturumu import RULESET
        assert len(RULESET)==64
        import pythoncom,pywintypes,win32com.client
        app=W.QApplication.instance() or W.QApplication([]);configure_app(app)
        window=MainWindow();result['pages']=list(window.pages)
        assert len(window.pages)==5
        assert window.studio_tabs.indexOf(window.pairing)>=0
        from AltyaziEsleme import plan
        assert plan(['Africa.S01E02.mkv'],['Africa.1x02.tr.srt'])[0]['target'].name=='Africa.S01E02.tr.srt'
        result['subtitle_pairing']=True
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
        for name in ['MediAsist-logo.png','check.svg','down.svg']:
            assert (ASSETS/'tasarim'/name).is_file(),name
        data=metadata(Path('Africa.2013.E01.Kalahari.720p.10bit.BluRay.2CH.x265-budgetbits.mkv'),'Dizi')
        target=target_for(Path('video.mkv'),data,dict(DEFAULTS['Dizi'],folder='Klasörleme yok'),'Dizi')
        assert 'S01E01' in target.name and '2CH.x265.HEVC-budgetbits' in target.name
        result.update(resources=str(ASSETS),state_root=str(BASE),sample_name=target.name,word_bridge=True,review_rules=True)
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
        with options.dogrula.open('x',encoding='utf8') as report:json.dump(result,report,ensure_ascii=False,indent=2)
    return 0 if result['ok'] else 1
