"""MKV's final plan stays in the workspace; no modal or native English buttons."""
import copy
from PySide6 import QtCore as C,QtWidgets as W
from PanelWidgets import W
from ModernArayuz import label,button,card,ActionGrid
from SesIzAdlari import LANGUAGES,metadata_changes


def plan_text(jobs):
    from IslemUyarlari import mkv_archive_target
    from MKVIslem import language,is_sdh
    lines=[]
    for job in jobs:
        lines+=['Kaynak: '+str(job['path']),'Hedef: '+str(mkv_archive_target(job))]
        tracks=job.get('audio_kept',[t for t in job['data'].get('tracks',[]) if t.get('type')=='audio'])+job.get('kept',[])
        changes=metadata_changes(job['data'],tracks)
        for track_id,name in changes['names'].items():lines.append(f"  İz adı · İz no {track_id}: {name or '(boş; dil etiketi kullanılacak)'}")
        for track_id,code in changes['languages'].items():lines.append(f'  Eksik dil etiketi · İz no {track_id}: {LANGUAGES.get(code,code)}')
        if job.get('embed_subtitle'):lines.append('  Türkçe ve varsayılan altyazı olarak eklenecek: '+job['embed_subtitle']['path'])
        audio=[t for t in job['data'].get('tracks',[]) if t.get('type')=='audio']
        selected=job.get('audio_kept',audio)
        for action,tracks in [('Korunacak altyazı',job.get('kept',[])),('Çıkarılacak altyazı',job.get('removed',[])),('Korunacak ses',selected),('Çıkarılacak ses',[t for t in audio if t not in selected])]:
            for t in tracks:
                props=t.get('properties',{});code=language(t);lang=LANGUAGES.get(code,'Dil belirtilmemiş' if code in ('','und','unknown') else code)
                features=[]
                if is_sdh(t):features.append('İşitme engelliler için açıklamalı')
                if props.get('forced_track'):features.append('Zorunlu gösterim')
                title=props.get('track_name') or 'İz adı yok'
                lines.append(f"  {action}: İz no {t.get('id','?')} · {lang} · {title}"+(' · '+', '.join(features) if features else ''))
        lines.append('')
    return '\n'.join(lines)


class InlineConfirmation:
    def __init__(self,page,layout):
        self.page=page;self.pending=None
        self.frame,body=card('preview');layout.addWidget(self.frame)
        body.addWidget(label('MKV işlemini onayla','section'))
        self.summary=label('','muted',True);body.addWidget(self.summary)
        self.details=W.QPlainTextEdit();self.details.setReadOnly(True);self.details.setMinimumHeight(180);self.details.setMaximumHeight(300);body.addWidget(self.details)
        self.apply_button=button('Onayla ve başlat',self.commit,'primary',tooltip='Burada gösterilen ses, altyazı, iz adı ve gömme planını uygular.')
        body.addLayout(ActionGrid([button('Vazgeç',self.cancel,tooltip='Planı kapatır; hiçbir dosyada işlem başlatmaz.'),self.apply_button]));self.frame.hide()

    def show(self,jobs):
        self.pending=copy.deepcopy(jobs)
        self.keep_backup=self.page.owner.preferences.get('mkv_backup',False)
        self.log_enabled=self.page.owner.preferences['mkv_log']
        summary=f'{len(jobs)} dosyada aşağıdaki değişiklikler uygulanacak. '+('Orijinal video yedeği saklanacak.' if self.keep_backup else 'Başarılı doğrulamadan sonra geçici yedek kaldırılacak.')
        if any(j.get('origin') for j in jobs):summary+=' ZIP/RAR aslı korunur; sonuç dosyaları arşivin yanına taşınır.'
        self.summary.setText(summary);self.details.setPlainText(plan_text(self.pending));self.frame.show()
        self.page.grid.parentWidget().setEnabled(False);self.page.track_controller.frame.setEnabled(False)
        def reveal():
            self.page.owner.page_wrappers['MKV Merkezi'].ensureWidgetVisible(self.frame,0,15)
            self.apply_button.setFocus()
        C.QTimer.singleShot(0,reveal)

    def cancel(self):
        self.pending=None;self.frame.hide();self.page.grid.parentWidget().setEnabled(True);self.page.track_controller.frame.setEnabled(True)

    def commit(self):
        if not self.pending:return
        from ModernModuller import mkv_clean
        from IslemUyarlari import mkv_archive_target
        jobs=self.pending;keep=self.keep_backup;log=self.log_enabled
        def done(results):
            states=dict(results)
            for job in self.page.jobs:
                key=str(job['path'])
                if key in states:
                    job['state']=states[key]
                    if job['state']=='Tamamlandı':job.pop('embed_subtitle',None)
                    if job.get('origin') and job['state']=='Tamamlandı':job['path']=mkv_archive_target(job);job.pop('origin',None)
            self.page.show_jobs(self.page.jobs)
            from IceriAktarma import cleanup_unused_staging
            cleanup_unused_staging(self.page.owner)
        started=self.page.owner.run_task(lambda cancel,progress:mkv_clean(jobs,cancel,progress,log,keep_backup=keep),done)
        if started:self.cancel()
