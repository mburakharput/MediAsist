"""Route mixed drops to the active page; stage ZIPs before planning."""
from pathlib import Path
from PySide6 import QtWidgets as W
from PanelWidgets import W
from IceriAktarma import discover,enrich,VIDEO,SUB,name_data,is_archive
from GuvenliDosya import Cancelled

def import_inputs(owner,inputs,destination,recursive=True,studio_page=None):
    studio=studio_page or owner.studio
    known=getattr(owner,'import_matches',{})
    resolve_series=destination!='İsimlendirme' or owner.naming.kind.currentText()=='Dizi'
    seen=getattr(owner,'import_zip_versions',set());versions=set();filtered=[]
    for value in inputs:
        path=Path(value)
        if is_archive(path) and path.is_file():
            if path.suffix.lower()!='.zip':
                from RarArsiv import canonical_volume
                try:path=canonical_volume(path)
                except ValueError:pass
            value=path
            info=path.stat();key=(destination,str(path.resolve()).casefold(),info.st_size,info.st_mtime_ns)
            # Subtitle Studio may reopen a previously staged archive after its
            # subtitles were removed from the working list. Archive/naming jobs
            # retain the existing duplicate guard to avoid repeated plans.
            if key in seen and destination!='Altyazı Stüdyosu':continue
            versions.add(key)
        filtered.append(value)
    if not filtered:
        owner.statusBar().showMessage('Bu ZIP / RAR dosyaları bu çalışma alanına zaten eklendi.',7000);return False
    def work(cancel,progress):
        found=discover(filtered,recursive,cancel,progress)
        videos=[p for p in found['paths'] if p.suffix.lower() in VIDEO]
        auto=destination=='Arşiv Düzenleyici' or (destination=='İsimlendirme' and bool(found['origins']))
        found['auto']=auto;found['metadata']={}
        if auto and resolve_series and not found['cancelled']:
            try:found['metadata']=enrich(videos,cancel,progress,known,found['origins'])
            except Cancelled:
                import shutil
                for folder in found['staged']:shutil.rmtree(folder,ignore_errors=True)
                found['cancelled']=True
        return found
    def done(found):
        if found['cancelled']:
            owner.statusBar().showMessage('İçe aktarma durduruldu; ZIP / RAR asılları korundu.',10000);return
        if found['origins']:owner.import_zip_versions=seen|versions
        owner.import_staged=getattr(owner,'import_staged',[])+found['staged']
        metadata=found['metadata'];chosen_any=False
        from ModernModuller import choose_series_match
        asked=set()
        for item in metadata.values():
            key=item.get('key')
            if item.get('candidates') and key not in asked:
                asked.add(key);chosen=choose_series_match(owner.naming if destination=='İsimlendirme' else owner.archive,item['candidates'])
                if chosen:known[key]=chosen;chosen_any=True
        owner.import_matches=known
        if chosen_any:
            def retry(cancel,progress):
                found['metadata']=enrich([p for p in found['paths'] if p.suffix.lower() in VIDEO],cancel,progress,known,found['origins'])
                return found
            owner.run_task(retry,display);return
        display(found)
    def display(found):
        videos=[p for p in found['paths'] if p.suffix.lower() in VIDEO]
        subtitles=[p for p in found['paths'] if p.suffix.lower() in SUB]
        target='Arşiv Düzenleyici' if found['auto'] else destination
        if destination not in ('MKV Merkezi','Altyazı Stüdyosu') and not videos and subtitles:
            owner.navigate('Altyazı Stüdyosu');owner.studio_tabs.setCurrentWidget(getattr(owner,'studio_workspace',owner.studio));studio.add_paths(subtitles)
        elif destination=='MKV Merkezi':
            owner.navigate(destination);owner.mkv.add_paths(videos,found['origins'])
        elif destination=='Altyazı Stüdyosu':
            owner.navigate(destination)
            if (videos and subtitles) or owner.studio_tabs.currentWidget() is owner.pairing:
                owner.studio_tabs.setCurrentWidget(owner.pairing);owner.pairing.add_paths(videos+subtitles)
            else:
                owner.studio_tabs.setCurrentWidget(getattr(owner,'studio_workspace',owner.studio))
                if subtitles:studio.add_paths(subtitles)
                if videos:studio.open_video_path(videos[0],inspect_embedded=True)
        elif destination=='İsimlendirme' and found['origins']:
            owner.naming.add_imported(videos,found['metadata'],found['origins'])
            owner.navigate('İsimlendirme')
        elif found['auto']:
            page=owner.archive;page.add_imported(videos,found['metadata'],found['origins'],inputs)
            owner.navigate('Arşiv Düzenleyici')
        else:
            page=owner.archive if destination=='Arşiv Düzenleyici' else owner.naming
            page.add_paths(videos)
            owner.navigate(target)
            if subtitles:studio.add_paths(subtitles)
        warnings=found['warnings']
        relevant=len(videos) if destination=='MKV Merkezi' else len(subtitles) if destination=='Altyazı Stüdyosu' and owner.studio_tabs.currentWidget() is not owner.pairing else len(videos)+len(subtitles)
        owner.statusBar().showMessage(f'{relevant} ilgili dosya bulundu. ZIP / RAR asılları korundu; hedefleri kontrol edip uygulayın.',12000)
        if not relevant:warnings=warnings+['Bu çalışma alanı için desteklenen dosya bulunamadı.']
        if warnings:W.QMessageBox.information(owner,'İçe aktarma sonucu','\n'.join(warnings[:25]))
    return owner.run_task(work,done)
