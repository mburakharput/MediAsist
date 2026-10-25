"""Explicit per-file MKV track choices, separate from the automatic subtitle rule."""
from pathlib import Path
import hashlib
from PySide6 import QtCore as C, QtWidgets as W
from PanelWidgets import W
from SesIzAdlari import track_name_update,has_metadata_changes
from ModernArayuz import label,button,card,table,ActionGrid


def manual_plan(data,audio_ids,subtitle_ids):
    from MKVIslem import planning_language as language
    tracks=data.get('tracks',[])
    audio=[t for t in tracks if t.get('type')=='audio'];subs=[t for t in tracks if t.get('type')=='subtitles']
    if not set(audio_ids)<={t['id'] for t in audio} or not set(subtitle_ids)<={t['id'] for t in subs}:raise ValueError('Seçim dosyanın parçalarıyla uyuşmuyor.')
    kept_audio=[t for t in audio if t['id'] in audio_ids]
    if audio and not kept_audio:raise ValueError('En az bir ses parçasını koruyun. Video parçaları her zaman korunur.')
    kept=[t for t in subs if t['id'] in subtitle_ids];removed=[t for t in subs if t['id'] not in subtitle_ids]
    default=next((t['id'] for t in kept if language(t) in ('tr','tur')),None)
    default_ok=all(bool(t.get('properties',{}).get('default_track'))==(t['id']==default) for t in subs)
    changed=len(kept_audio)!=len(audio) or bool(removed) or not default_ok or bool(has_metadata_changes(data,kept_audio+kept))
    return dict(audio_kept=kept_audio,kept=kept,removed=removed,unclear=[],default_id=default,state='Hazır' if changed else 'Zaten uygun',manual_tracks=True)


def matching_turkish_srt(video,allow_untagged=False):
    video=Path(video);names={video.stem.casefold()+tag+'.srt' for tag in ['.tr','.tur','.turkish']}
    if allow_untagged:names.add(video.stem.casefold()+'.srt')
    matches=[p for p in video.parent.iterdir() if p.is_file() and not p.is_symlink() and p.name.casefold() in names]
    if len(matches)>1:raise ValueError('Birden fazla eş Türkçe SRT var; otomatik seçim yapılmadı.')
    return matches[0] if matches else None


def embedding_plan(job,path):
    from AltyaziMotoru import read_srt
    from MKVIslem import planning_language as language
    if not job.get('data') or job['state']=='Tamamlandı' or job['state'].startswith('Hata:'):raise ValueError('Önce video parçalarını yeniden tarayın.')
    from SesIzAdlari import is_embedded
    if any(is_embedded(t) for t in job.get('kept',[])):
        raise ValueError('Daha önce gömülmüş MediAsist Türkçe parçası var. Değiştirmek için önce o parçanın Koru işaretini kaldırın.')
    raw,_=read_srt(path)
    return dict(embed_subtitle=dict(path=str(path),hash=hashlib.sha256(raw).hexdigest()),state='Elle kontrol gerekli' if job.get('unclear') else 'Hazır')


def displayed_tracks(job):
    tracks=list(job.get('data',{}).get('tracks',[]))
    if job.get('embed_subtitle'):
        tracks.append(dict(id=-1,type='external_subtitles',codec='SubRip/SRT',properties=dict(language='tur',default_track=True,track_name='')))
    return tracks


class TrackController:
    def __init__(self,page,layout):
        self.page=page;self.loading=False
        f,fl=card();self.frame=f;layout.addWidget(f,1)
        top=W.QHBoxLayout();self.title=label('Dosyanın içindeki parçalar','section');self.title.setWordWrap(True);top.addWidget(self.title,1);fl.addLayout(top)
        self.untagged=W.QCheckBox('Etiketsiz, video ile aynı adlı .srt dosyalarını Türkçe kabul et');self.untagged.setToolTip('Yalnız içeriğinin Türkçe olduğunu biliyorsanız açın. .en gibi başka dil etiketli dosyalar seçilmez.');fl.addWidget(self.untagged)
        self.grid=table(['KORU','TÜR / ID','DİL','BİÇİM / KANAL','İZ ADI / YENİ AD','ÖZELLİKLER'])
        self.grid.setColumnWidth(0,50);self.grid.horizontalHeader().setSectionResizeMode(4,W.QHeaderView.ResizeMode.Stretch);self.grid.setMinimumHeight(170);fl.addWidget(self.grid)
        fl.addLayout(ActionGrid([button('Otomatik kurala dön',self.automatic,tooltip='Seçili dosyada tüm sesleri korur; normal Türkçe/İngilizce altyazıları seçer. Belirsiz diller kontrol için ayrılır.'),button('Seçili dosyayı yeniden tara',self.rescan,tooltip='Seçili dosyanın güncel ses, video ve altyazı parçalarını yeniden okur.'),button('Eş Türkçe SRT’leri gömme planına ekle',self.embed,tooltip='Listedeki videoların yanında aynı adlı Türkçe SRT arar. Tek eşleşmeyi Türkçe ve varsayılan olarak gömme planına ekler; işlem onayla başlar.'),page.clean_button]))
        self.note=label('Yukarıdaki listeden bir dosya seçin. İşaretli ses ve altyazı parçaları korunur; işareti kaldırılanlar temizlik planına eklenir.','muted',True);fl.addWidget(self.note)
        self.grid.itemChanged.connect(self.changed);page.grid.currentCellChanged.connect(lambda *_:self.show_current())

    def current(self):
        index=self.page.grid.currentRow()
        return self.page.jobs[index] if 0<=index<len(self.page.jobs) else None

    def show_current(self):
        self.loading=True
        try:
            job=self.current();self.grid.setRowCount(0)
            if not job or not job.get('data'):
                self.title.setText('Dosyanın içindeki parçalar');self.note.setText('Yukarıdaki listeden bir dosya seçin. İşaretli ses ve altyazı parçaları korunur.');return
            if job['state']=='Tamamlandı' or job['state'].startswith('Hata:'):
                self.title.setText(job['path'].name);self.note.setText('İşlem sonrası güncel parçaları görmek veya yeni seçim yapmak için “Seçili dosyayı yeniden tara” düğmesini kullanın.');return
            from MKVIslem import language,is_sdh
            self.title.setText(job['path'].name)
            tracks=displayed_tracks(job);self.grid.setRowCount(len(tracks))
            audio=job.get('audio_kept',[t for t in tracks if t.get('type')=='audio'])
            kept_ids={t['id'] for t in audio+job.get('kept',[])+job.get('unclear',[])}
            for index,track in enumerate(tracks):
                kind=track.get('type');editable=kind in ('audio','subtitles');props=track.get('properties',{})
                check=W.QTableWidgetItem();check.setData(C.Qt.ItemDataRole.UserRole,track['id']);check.setFlags(C.Qt.ItemFlag.ItemIsEnabled|(C.Qt.ItemFlag.ItemIsUserCheckable if editable else C.Qt.ItemFlag.NoItemFlags));check.setCheckState(C.Qt.CheckState.Checked if not editable or track['id'] in kept_ids else C.Qt.CheckState.Unchecked);self.grid.setItem(index,0,check)
                tags=[]
                if props.get('default_track') and (not job.get('embed_subtitle') or kind not in ('subtitles',)):tags.append('Varsayılan')
                if kind=='external_subtitles':tags.append('Eklenecek')
                if props.get('forced_track'):tags.append('Forced')
                if is_sdh(track):tags.append('SDH')
                codec=track.get('codec','')
                if kind=='audio':codec+=f" · {props.get('audio_channels','?')} kanal"
                name=track_name_update(track)
                for column,value in enumerate([f"{dict(audio='Ses',subtitles='Altyazı',video='Video',external_subtitles='Yeni altyazı').get(kind,kind)} · {track['id']}",language(track),codec,name if name is not None else props.get('track_name',''),', '.join(tags)],1):
                    item=W.QTableWidgetItem(value);item.setToolTip(('Mevcut: '+(props.get('track_name') or '(boş)')+' → Uygulanacak: '+(name or '(boş; dil etiketi kullanılacak)')) if column==4 and name is not None and name!=props.get('track_name','') else value);self.grid.setItem(index,column,item)
            self.note.setText(('Harici Türkçe altyazı varsayılan olarak eklenecek. ' if job.get('embed_subtitle') else '')+('Elle seçim etkin. ' if job.get('manual_tracks') else 'Otomatik plan gösteriliyor; tüm sesler korunur. ')+('Belirsiz dil var; seçiminizi elle doğrulayın. ' if job.get('unclear') else '')+'Mevcut dil etiketleri korunur; eksik olanlar yalnız güvenilir parça adından tamamlanır. Ek dil adı yazılmaz; yinelenen dil adları temizlenir. İşaretli parçalar korunur. Değişiklikler yalnız temizleme onayından sonra uygulanır.')
        finally:self.loading=False

    def changed(self,item):
        if self.loading or item.column()!=0:return
        job=self.current()
        if not job or not job.get('data'):return
        audio_ids=[];sub_ids=[];tracks={t['id']:t for t in displayed_tracks(job)}
        for i in range(self.grid.rowCount()):
            check=self.grid.item(i,0)
            if check.checkState()!=C.Qt.CheckState.Checked:continue
            track=tracks[check.data(C.Qt.ItemDataRole.UserRole)]
            if track['type']=='audio':audio_ids.append(track['id'])
            elif track['type']=='subtitles':sub_ids.append(track['id'])
        try:
            job.update(manual_plan(job['data'],audio_ids,sub_ids))
            if job.get('embed_subtitle'):job['state']='Hazır'
        except ValueError as exc:
            self.page.owner.statusBar().showMessage(str(exc),7000);self.show_current();return
        self.update_summary();self.show_current()

    def update_summary(self):
        job=self.current();index=self.page.grid.currentRow()
        if not job:return
        audio=[t for t in job.get('data',{}).get('tracks',[]) if t.get('type')=='audio']
        kept_audio=job.get('audio_kept',audio)
        values=[f"{len(kept_audio)} ses · {len(job.get('kept',[]))+bool(job.get('embed_subtitle'))} altyazı",f"{len(audio)-len(kept_audio)} ses · {len(job.get('removed',[]))} altyazı",'Türkçe' if job.get('default_id') is not None else 'Yok',job['state']]
        for column,value in enumerate(values,1):self.page.grid.setItem(index,column,W.QTableWidgetItem(value))

    def automatic(self):
        job=self.current()
        if not job or not job.get('data') or job['state']=='Tamamlandı' or job['state'].startswith('Hata:'):return
        from MKVIslem import plan
        kept,removed,unclear,default=plan(job['data'])
        job.pop('audio_kept',None);job.pop('manual_tracks',None);job.pop('embed_subtitle',None)
        default_ok=all(bool(t.get('properties',{}).get('default_track'))==(t['id']==default) for t in job['data'].get('tracks',[]) if t.get('type')=='subtitles')
        job.update(kept=kept,removed=removed,unclear=unclear,default_id=default,state='Elle kontrol gerekli' if unclear else 'Zaten uygun' if not removed and default_ok and not has_metadata_changes(job['data']) and job['path'].suffix.lower()=='.mkv' else 'Hazır')
        self.update_summary();self.show_current()

    def embed(self):
        allow_untagged=self.untagged.isChecked();jobs=list(self.page.jobs)
        def work(cancel,progress):
            plans=[];errors=[]
            for index,job in enumerate(jobs):
                if cancel.is_set():break
                progress(f"Türkçe SRT eşleştirme {index+1}/{len(jobs)}: {job['path'].name}")
                try:
                    match=matching_turkish_srt(job['path'],allow_untagged)
                    if match:plans.append((job,embedding_plan(job,match)))
                except Exception as exc:errors.append(job['path'].name+': '+str(exc))
            return plans,errors
        def done(result):
            plans,errors=result
            for job,update in plans:job.update(update)
            self.page.show_jobs(self.page.jobs)
            self.page.owner.statusBar().showMessage(f'{len(plans)} dosyaya Türkçe gömme planı eklendi. Onayla ve uygula ile başlatın.',12000)
            if errors:W.QMessageBox.warning(self.page,'Gömme planına eklenemeyenler','\n'.join(errors))
            elif not plans:W.QMessageBox.information(self.page,'Eş Türkçe SRT bulunamadı','Videoyla aynı adlı .tr.srt / .tur.srt aranır. Etiketsiz .srt Türkçeyse üstteki seçeneği işaretleyin.')
        self.page.owner.run_task(work,done)

    def rescan(self):
        job=self.current()
        if not job:return
        from IslemUyarlari import mkv_scan_paths
        def done(results):
            if not results:return
            replacement=results[0]
            if job.get('origin'):replacement['origin']=job['origin']
            jobs=[replacement if old is job else old for old in self.page.jobs];self.page.show_jobs(jobs)
        self.page.owner.run_task(lambda cancel,progress:mkv_scan_paths([job['path']],cancel,progress),done)
