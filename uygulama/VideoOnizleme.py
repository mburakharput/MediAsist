"""Read-only local video playback with the Studio working-copy subtitles."""
import html
import re
from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PanelWidgets import W
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink, QMediaMetaData
from AltyaziMotoru import stamp


def visible_text(cues, position):
    # Half-open intervals also handle overlapping and unordered SRT cues.
    return '\n'.join(c['text'] for c in cues if c['start'] <= position < c['end'])


class ClickSeekSlider(W.QSlider):
    def mousePressEvent(self,event):
        if event.button()==C.Qt.MouseButton.LeftButton and self.maximum()>self.minimum():
            option=W.QStyleOptionSlider();self.initStyleOption(option)
            style=self.style();control=W.QStyle.ComplexControl.CC_Slider
            handle=style.subControlRect(control,option,W.QStyle.SubControl.SC_SliderHandle,self)
            groove=style.subControlRect(control,option,W.QStyle.SubControl.SC_SliderGroove,self)
            if not handle.contains(event.position().toPoint()):
                if self.orientation()==C.Qt.Orientation.Horizontal:
                    position=event.position().x()-groove.left()-handle.width()/2;span=groove.width()-handle.width()
                else:
                    position=event.position().y()-groove.top()-handle.height()/2;span=groove.height()-handle.height()
                value=W.QStyle.sliderValueFromPosition(self.minimum(),self.maximum(),round(position),max(1,span),option.upsideDown)
                self.setValue(value);self.sliderMoved.emit(value)
        super().mousePressEvent(event)


class VideoSurface(W.QWidget):
    clicked=C.Signal()
    def mouseReleaseEvent(self,event):
        if event.button()==C.Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit();event.accept();return
        super().mouseReleaseEvent(event)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.frame = G.QImage(); self.subtitle = '';self.entries=[];self.position_ms=0
        from SubtitleRendu import SubtitlePainter
        self.subtitle_painter=SubtitlePainter()
        self.setMinimumSize(300, 190)
        self.setSizePolicy(W.QSizePolicy.Policy.Expanding, W.QSizePolicy.Policy.Expanding)

    def set_frame(self, frame):
        image = frame.toImage()
        if not image.isNull(): self.frame = image; self.update()

    def set_subtitle(self, text):
        self.subtitle=text
        self.entries=[(dict(text=text,start=0,end=360000000),{})] if text else []
        self.update()

    def set_entries(self,entries,position):
        animated=any(options.get('placement')=='move' or options.get('fade_in') or options.get('fade_out') for _,options in entries)
        changed=entries!=self.entries or (animated and position!=self.position_ms)
        self.entries=entries;self.position_ms=position;self.subtitle='\n'.join(cue['text'] for cue,_ in entries)
        if changed:self.update()

    def paintEvent(self, event):
        painter = G.QPainter(self); painter.fillRect(self.rect(), G.QColor('#0c1929'))
        rect=C.QRectF(self.rect())
        if not self.frame.isNull():
            size = self.frame.size().scaled(self.size(), C.Qt.AspectRatioMode.KeepAspectRatio)
            rect = C.QRect(C.QPoint((self.width()-size.width())//2, (self.height()-size.height())//2), size)
            painter.drawImage(rect, self.frame)
        else:
            painter.setPen(G.QColor('#acc7d7'))
            painter.drawText(self.rect(), C.Qt.AlignmentFlag.AlignCenter, 'Video seçin')
        if self.entries:self.subtitle_painter.draw(painter,C.QRectF(rect),self.entries,self.position_ms)
        painter.end()


class WaveformTimeline(W.QWidget):
    """Read-only waveform view with review-only cue boundary drags."""
    seekRequested=C.Signal(int)
    boundaryRequested=C.Signal(str,int)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.wave=None;self.current_ms=0;self.cue=None;self.zoom=1;self.offset_ms=0
        self.drag_boundary=None
        self.setMinimumHeight(95);self.setMaximumHeight(145)
        self.setToolTip('Dalga: tıklayarak sahneye git; altyazı işaretçisini sürükleyerek zaman öner. Onay olmadan değişiklik yapılmaz.')

    def set_wave(self,wave):
        self.wave=wave;self.offset_ms=0;self.update()

    def set_view(self,zoom,offset_ms=0):
        self.zoom=max(1,min(16,int(zoom)));self.offset_ms=max(0,int(offset_ms));self.update()

    def set_cue(self,cue):
        self.cue=dict(cue) if cue else None;self.update()

    def _range(self):
        duration=self.wave.duration_ms if self.wave else 1
        window=max(1,duration//self.zoom)
        start=min(self.offset_ms,max(0,duration-window))
        return start,start+window

    def _to_x(self,ms):
        a,b=self._range();return round((ms-a)*max(1,self.width()-1)/max(1,b-a))

    def _to_ms(self,x):
        a,b=self._range();return max(0,min(self.wave.duration_ms if self.wave else 0,
                 round(a+max(0,min(self.width()-1,x))*max(1,b-a)/max(1,self.width()-1))))

    def paintEvent(self,event):
        painter=G.QPainter(self);painter.fillRect(self.rect(),self.palette().base())
        painter.setRenderHint(G.QPainter.RenderHint.Antialiasing,False)
        if not self.wave:
            painter.setPen(self.palette().text().color());painter.drawText(self.rect(),C.Qt.AlignmentFlag.AlignCenter,'Dalga formunu oluştur');return
        a,b=self._range();w=max(1,self.width());h=self.height();mid=h//2
        painter.setPen(G.QPen(G.QColor('#4db5c4'),1))
        n=len(self.wave.peaks)
        for x in range(w):
            first=max(0,min(n-1,int((a+(b-a)*x/w)*n/max(1,self.wave.duration_ms))))
            last=max(first+1,min(n,int((a+(b-a)*(x+1)/w)*n/max(1,self.wave.duration_ms))+1))
            height=round(max(self.wave.peaks[first:last],default=0)*(h-24)/2)
            painter.drawLine(x,mid-height,x,mid+height)
        if self.cue:
            for boundary,color in (('start','#28a745'),('end','#f0a13d')):
                ms=self.cue.get(boundary,-1)
                if a<=ms<=b:
                    x=self._to_x(ms);painter.setPen(G.QPen(G.QColor(color),2));painter.drawLine(x,5,x,h-5)
        if a<=self.current_ms<=b:
            x=self._to_x(self.current_ms);painter.setPen(G.QPen(G.QColor('#e35d66'),2));painter.drawLine(x,0,x,h)
        painter.setPen(self.palette().text().color())
        from AltyaziMotoru import stamp
        painter.drawText(5,13,stamp(a));painter.drawText(max(0,w-125),13,stamp(b))

    def mousePressEvent(self,event):
        if event.button()!=C.Qt.MouseButton.LeftButton or not self.wave:return
        x=event.position().x();self.drag_boundary=None
        if self.cue:
            options=[(abs(x-self._to_x(self.cue[key])),key) for key in ('start','end')]
            distance,key=min(options)
            if distance<=9:self.drag_boundary=key
        if self.drag_boundary is None:self.seekRequested.emit(self._to_ms(x))
        event.accept()

    def mouseReleaseEvent(self,event):
        if self.drag_boundary is not None and self.wave:
            self.boundaryRequested.emit(self.drag_boundary,self._to_ms(event.position().x()))
        self.drag_boundary=None;event.accept()


class VideoPanel(W.QFrame):
    def __init__(self, studio):
        super().__init__(studio); self.setObjectName('card'); self.studio = studio
        self.path = None; self.play_until = None;self._working_caches=[];self._scan_generation=0
        from ModernArayuz import label, button, combo
        outer = W.QVBoxLayout(self);outer.setContentsMargins(10,8,10,8);outer.setSpacing(8)
        header = W.QHBoxLayout();self.open_button=button('Video önizleme',self.open_related_video)
        self.other_video_button=button('Video aç',self.open_video,tooltip='Başka video aç');self.other_video_button.setAccessibleName('Başka video aç');header.addWidget(self.other_video_button)
        self.collapse_button=button('Kapat',self.hide_preview);header.addWidget(self.collapse_button)
        # Only one visible video-opening action: the one beside subtitle import.
        # Choosing another file remains possible from the video context menu.
        self.other_video_button.hide()
        self.body=W.QWidget();layout=W.QVBoxLayout(self.body);layout.setContentsMargins(0,0,0,0);layout.setSpacing(8);outer.addWidget(self.body)
        self.filename = label('Video seçilmedi','muted',True)
        titlebar=W.QHBoxLayout();titlebar.addWidget(self.filename,1);titlebar.addWidget(self.collapse_button);layout.addLayout(titlebar)
        self.technical_label=label('','muted',True);self.technical_label.setTextFormat(C.Qt.TextFormat.PlainText);self.technical_label.setAccessibleName('Video teknik bilgileri');self.technical_label.hide();layout.addWidget(self.technical_label)
        self.embedded_tracks=combo(['Harici / çalışma altyazısı']);self.embedded_tracks.setToolTip('Videonun içindeki altyazı izlerini inceleyin. Görüntü tabanlı izler ayrıca belirtilir.');self.embedded_tracks.currentIndexChanged.connect(self.embedded_selected);layout.addWidget(self.embedded_tracks)
        self.export_copy_button=button('Gömülü altyazıyı SRT olarak kaydet',self.export_embedded_copy);self.export_copy_button.hide();layout.addWidget(self.export_copy_button)
        self.surface = VideoSurface();self.surface.setMaximumHeight(320); layout.addWidget(self.surface,1)
        self.surface.setCursor(C.Qt.CursorShape.PointingHandCursor)
        self.surface.setToolTip('Videoyu oynatmak veya duraklatmak için görüntüye tıklayın.')
        self.surface.clicked.connect(self.toggle)
        self.surface.setContextMenuPolicy(C.Qt.ContextMenuPolicy.CustomContextMenu);self.surface.customContextMenuRequested.connect(self.show_video_menu)
        self.player = QMediaPlayer(self); self.audio = QAudioOutput(self); self.audio.setVolume(.5)
        self.player.setAudioOutput(self.audio); self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink); self.sink.videoFrameChanged.connect(self.surface.set_frame)
        self.position = ClickSeekSlider(C.Qt.Orientation.Horizontal); self.position.setRange(0,0);self.position.setToolTip('Zaman çubuğuna tıklayarak sahneye gidin; sürükleyerek de ilerleyebilirsiniz.');self.position.setAccessibleName('Video zaman çizelgesi')
        self.position.sliderMoved.connect(self.seek); layout.addWidget(self.position)
        self.waveform=WaveformTimeline(self);layout.addWidget(self.waveform)
        self.waveform.seekRequested.connect(self.seek)
        self.waveform.boundaryRequested.connect(self._wave_boundary)
        wavebar=W.QHBoxLayout()
        self.wave_button=button('Dalga formunu oluştur',self.generate_waveform);wavebar.addWidget(self.wave_button)
        wavebar.addWidget(label('Yakınlaştırma','muted'))
        self.wave_zoom=W.QSpinBox(self);self.wave_zoom.setRange(1,16);self.wave_zoom.setValue(1)
        self.wave_zoom.valueChanged.connect(self._wave_view);wavebar.addWidget(self.wave_zoom)
        self.wave_pan=W.QSlider(C.Qt.Orientation.Horizontal,self);self.wave_pan.setRange(0,1000)
        self.wave_pan.valueChanged.connect(self._wave_view);wavebar.addWidget(self.wave_pan,1)
        layout.addLayout(wavebar)
        self._wave_generation=0
        self.clock = label('00:00:00,000 / 00:00:00,000','muted'); layout.addWidget(self.clock)
        bar=W.QHBoxLayout();bar.setSpacing(6)
        def icon_button(title,command,icon):
            control=button('',command,tooltip=title);control.setAccessibleName(title)
            control.setIcon(self.style().standardIcon(icon));control.setIconSize(C.QSize(18,18));control.setFixedSize(34,32);control.setStyleSheet('QPushButton { padding: 3px; border-radius: 7px; }')
            return control
        icons=W.QStyle.StandardPixmap
        self.previous_cue_button=icon_button('Önceki altyazıya git',lambda:self.seek_cue(-1),icons.SP_MediaSkipBackward)
        self.back_button=icon_button('5 saniye geri',lambda:self.seek(self.player.position()-5000),icons.SP_MediaSeekBackward)
        self.play_button=icon_button('Oynat',self.toggle,icons.SP_MediaPlay)
        self.forward_button=icon_button('5 saniye ileri',lambda:self.seek(self.player.position()+5000),icons.SP_MediaSeekForward)
        self.next_cue_button=icon_button('Sonraki altyazıya git',lambda:self.seek_cue(1),icons.SP_MediaSkipForward)
        self.mute_button=icon_button('Sesi kapat / aç',lambda:self.audio.setMuted(not self.audio.isMuted()),icons.SP_MediaVolume)
        self.audio.mutedChanged.connect(lambda muted:self.mute_button.setIcon(self.style().standardIcon(icons.SP_MediaVolumeMuted if muted else icons.SP_MediaVolume)))
        for control in (self.previous_cue_button,self.back_button,self.play_button,self.forward_button,self.next_cue_button,self.mute_button):bar.addWidget(control)
        bar.addStretch();layout.addLayout(bar)
        speedbar=W.QHBoxLayout(); speedbar.addWidget(label('Hız','muted'))
        self.speed=combo(['0.5×','0.75×','1×','1.25×','1.5×','2×']);self.speed.setCurrentText('1×')
        self.speed.currentTextChanged.connect(lambda text:self.player.setPlaybackRate(float(text.rstrip('×'))))
        from VideoHizi import install as install_speed
        install_speed(self,speedbar)
        speedbar.addWidget(label('Ses','muted'));self.volume=W.QSlider(C.Qt.Orientation.Horizontal);self.volume.setRange(0,100);self.volume.setValue(50)
        self.volume.valueChanged.connect(lambda value:self.audio.setVolume(value/100));speedbar.addWidget(self.volume);layout.addLayout(speedbar)
        selected=W.QHBoxLayout();selected.addWidget(button('Satıra git',self.jump_to_cue));selected.addWidget(button('Satırı oynat',self.play_cue));layout.addLayout(selected)
        capture=W.QHBoxLayout();capture.addWidget(button('Başlangıcı al',lambda:self.capture_time('start')));capture.addWidget(button('Bitişi al',lambda:self.capture_time('end')));layout.addLayout(capture)
        layout.addWidget(label('Başlangıcı / bitişi al, video zamanını satır editörüne yazar. Satırı güncelle ile onaylayın. Kaynak video değiştirilmez.','muted',True))
        self.message=label('','muted',True);layout.addWidget(self.message)
        self.player.durationChanged.connect(self.duration_changed);self.player.positionChanged.connect(self.update_position)
        self.player.playbackStateChanged.connect(self.playback_changed);self.player.errorOccurred.connect(self.failed)
        self.player.mediaStatusChanged.connect(self.media_status)
        self.player.tracksChanged.connect(lambda:self.player.setActiveSubtitleTrack(-1))
        # The media clock can update less often than the video. Refresh text independently.
        self.timer=C.QTimer(self);self.timer.setInterval(60);self.timer.timeout.connect(self.update_subtitle);self.timer.start()
        self._cue_timeline=None;self._cue_timeline_source=None;self._cue_timeline_row=None
        self.studio.text.textChanged.connect(self._subtitle_edit_changed);self.studio.start.textChanged.connect(self._subtitle_edit_changed);self.studio.end.textChanged.connect(self._subtitle_edit_changed)
        if hasattr(self.studio,'lines'):self.studio.lines.itemChanged.connect(self._subtitle_edit_changed)
        self.setMinimumWidth(300);self.setSizePolicy(W.QSizePolicy.Policy.Preferred,W.QSizePolicy.Policy.Maximum)
        self.body.hide();self.collapse_button.hide()
        self.destroyed.connect(lambda *_,caches=self._working_caches:[cache.cleanup() for cache in caches])

    def subtitle_menu(self):
        menu=W.QMenu(self)
        group=menu.addMenu('Altyazılar')
        hidden=group.addAction('Altyazıyı gizle');hidden.setCheckable(True);hidden.setChecked(getattr(self,'_suppress_overlay',False))
        def hide():self._suppress_overlay=True;self.update_subtitle()
        hidden.triggered.connect(hide)
        working=group.addAction('Harici / çalışma altyazısı');working.setCheckable(True);working.setChecked(self.embedded_tracks.currentIndex()==0 and not getattr(self,'_suppress_overlay',False))
        working.triggered.connect(lambda:self.select_embedded_track(0))
        group.addSeparator()
        for index,track in enumerate(getattr(self,'_embedded_records',[]),1):
            action=group.addAction(self.embedded_tracks.itemText(index));action.setCheckable(True)
            action.setChecked(self.embedded_tracks.currentIndex()==index and not getattr(self,'_suppress_overlay',False))
            action.setEnabled(track['text_supported'])
            if not track['text_supported']:action.setToolTip('Görüntü tabanlı iz; metin için OCR gerekir.')
            action.triggered.connect(lambda checked=False,index=index:self.select_embedded_track(index))
        group.addSeparator();group.addAction('Altyazı izlerini yenile',lambda:self.scan_embedded(False))
        audio=menu.addMenu('Ses izleri')
        audio_tracks=self.player.audioTracks()
        for index,metadata in enumerate(audio_tracks):
            title=metadata.value(QMediaMetaData.Key.Title) or ''
            language=metadata.value(QMediaMetaData.Key.Language)
            try:native=C.QLocale(language).nativeLanguageName() if language not in (None,C.QLocale.Language.AnyLanguage) else ''
            except (TypeError,ValueError):native=str(language or '')
            text=' · '.join(str(value) for value in (native,title) if value) or 'Ses '+str(index+1)
            action=audio.addAction(text);action.setCheckable(True);action.setChecked(self.player.activeAudioTrack()==index)
            action.triggered.connect(lambda checked=False,index=index:self.player.setActiveAudioTrack(index))
        if not audio_tracks:audio.addAction('Ses izi bulunamadı / video henüz açılmadı').setEnabled(False)
        menu.addAction('Başka video aç',self.open_video)
        return menu

    def show_video_menu(self,position):
        menu=self.subtitle_menu();menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.surface.mapToGlobal(position))

    def select_embedded_track(self,index):
        origin=getattr(self.studio,'embedded_origin',None)
        if self.embedded_tracks.currentIndex()==index:
            self._suppress_overlay=False
            if index==0 or (origin and origin['track']['index']==getattr(self,'_embedded_records',[])[index-1]['index']):self.update_subtitle();return
            self.embedded_selected(index)
        else:self.embedded_tracks.setCurrentIndex(index)

    def open_related_video(self):
        from VideoAltyazi import companion_videos
        origin=getattr(self.studio,'embedded_origin',None)
        candidates=[Path(origin['video'])] if origin else companion_videos(Path(self.studio.sub_origin['source']) if getattr(self.studio,'sub_origin',None) else self.studio.path) if self.studio.path else []
        if len(candidates)==1:
            if self.path!=candidates[0].resolve():self.load_path(candidates[0]);self.scan_embedded(auto_open=False)
            self.body.show();self.collapse_button.show();return
        if len(candidates)>1:
            self.message.setText('Birden fazla eş video var; kullanmak istediğiniz videoyu seçin.')
            self.open_video();return
        if self.path is not None:self.body.show();self.collapse_button.show();return
        self.open_video()

    def scan_embedded(self,auto_open=False):
        if self.path is None:return
        from VideoAltyazi import video_details
        video=self.path;self._scan_generation+=1;generation=self._scan_generation
        def complete(details):
            if self.path!=video or generation!=self._scan_generation:return
            tracks=details['tracks'];self.technical_label.setText(details['summary']);self.technical_label.setToolTip(details['summary']);self.technical_label.setVisible(bool(details['summary']))
            self._embedded_records=tracks;self.embedded_tracks.blockSignals(True);self.embedded_tracks.clear();self.embedded_tracks.addItem('Harici / çalışma altyazısı')
            for track in tracks:
                tags=track.get('tags',{});kind='' if track['text_supported'] else ' · görüntü tabanlı'
                text=' · '.join(str(x) for x in (track['index'],tags.get('language','und'),track.get('codec_name',''),tags.get('title','')) if x!='')+kind
                self.embedded_tracks.addItem(text)
            self.embedded_tracks.blockSignals(False)
            if auto_open:
                first=next((i for i,track in enumerate(tracks,1) if track['text_supported'] and track.get('tags',{}).get('language') in ('tr','tur')),None)
                if first is None:first=next((i for i,track in enumerate(tracks,1) if track['text_supported']),None)
                if first is not None:self.embedded_tracks.setCurrentIndex(first)
                elif tracks:self.message.setText('Gömülü altyazılar görüntü tabanlı. İzler listelendi; metin için OCR gerekir.')
                else:self.message.setText('Bu videoda gömülü altyazı izi bulunamadı.')
        self.studio.owner.run_task(lambda cancel,progress:video_details(video,cancel),complete)

    def embedded_selected(self,index):
        self._suppress_overlay=False
        records=getattr(self,'_embedded_records',[])
        if not 1<=index<=len(records) or self.path is None:return
        track=records[index-1]
        if not track['text_supported']:
            self._suppress_overlay=True
            self.message.setText('Bu iz görüntü tabanlıdır. SRT metnine otomatik çevrilmez; MKV Merkezi → Ayıkla ile özgün olarak çıkarabilirsiniz.');return
        if self.studio.is_dirty() and not self.studio.owner.confirm('Gömülü altyazı açılsın mı?','Bu sütundaki kaydedilmemiş düzenleme bırakılacak.'):
            self.embedded_tracks.blockSignals(True);self.embedded_tracks.setCurrentIndex(0);self.embedded_tracks.blockSignals(False);return
        from VideoAltyazi import extract_working_copy
        from Yollar import ANA_KLASOR
        video=self.path;generation=self._scan_generation
        def complete(result):
            cache,path=result
            if self.path!=video or generation!=self._scan_generation:cache.cleanup();return
            self._working_caches.append(cache)
            if not hasattr(self.studio,'_embedded_origins'):self.studio._embedded_origins={}
            from AltyaziMotoru import read_srt
            origin=dict(video=str(video),track=track,baseline=read_srt(path)[1])
            self.studio._embedded_origins[str(path.resolve())]=origin
            self.studio.load_path(path);self.studio.embedded_origin=origin
            self.export_copy_button.show()
            self.message.setText('Gömülü altyazı SRT çalışma kopyasında açıldı. Video değiştirilmez; özgün ASS efektleri bu metin görünümünde korunmayabilir.')
        self.studio.owner.run_task(lambda cancel,progress:extract_working_copy(video,track,ANA_KLASOR/'OnizlemeOnbellek',cancel),complete)

    def export_embedded_copy(self):
        return self.studio.export_srt()

    def open_video(self):
        initial=str(self.studio.path.parent) if self.studio.path else ''
        name,_=W.QFileDialog.getOpenFileName(self,'Önizleme için video seçin',initial,'Video (*.mkv *.mp4 *.avi *.m4v *.mov *.webm *.ts *.wmv);;Tüm dosyalar (*)')
        if name:
            try:self.load_path(Path(name));self.scan_embedded(auto_open=False)
            except (ValueError,OSError) as exc:self.message.setText(str(exc))

    def load_path(self,path):
        self._cue_timeline=None;self._cue_timeline_source=None;self._cue_timeline_row=None
        path=Path(path).resolve()
        if not path.is_file():raise ValueError('Video dosyası bulunamadı.')
        self._wave_generation+=1;self.wave_button.setEnabled(True);self.waveform.set_wave(None);self.technical_label.clear();self.technical_label.hide();self.player.stop();self.play_until=None;self.path=path;self.surface.frame=G.QImage();self.surface.update()
        self.filename.setText(path.name);self.filename.setToolTip(str(path));self.message.setText('Video açılıyor…')
        self.player.setSource(C.QUrl.fromLocalFile(str(path)));self.body.show();self.collapse_button.show();self.show()
        if hasattr(self.studio,'remove_video_button'):self.studio.remove_video_button.setEnabled(True)
        if hasattr(self.studio,'workbench'):self.studio.workbench.fit_preview(getattr(self,'reference_compact',False))

    def duration_changed(self,duration):
        self.position.setRange(0,min(duration,2147483647));self.update_position(self.player.position())

    def update_position(self,value):
        if not self.position.isSliderDown():self.position.setValue(min(value,2147483647))
        self.clock.setText(stamp(value)+' / '+stamp(self.player.duration()))
        self.waveform.current_ms=value;self.waveform.update()
        if self.play_until is not None and value>=self.play_until:
            end=self.play_until;self.play_until=None;self.player.pause();self.player.setPosition(end)
        self.update_subtitle()

    def _subtitle_edit_changed(self,*_):
        self._cue_timeline=None
        self.update_subtitle()

    def update_subtitle(self):
        if not self.path or getattr(self,'_suppress_overlay',False):
            self.surface.set_subtitle('');return
        position=self.player.position();source_cues=self.studio.cues;cues=source_cues
        row=self.studio.active_row
        if 0<=row<len(cues):
            try:
                draft=self.studio.editor_value();cues=[draft if i==row else cue for i,cue in enumerate(cues)]
            except ValueError:pass
        controls=getattr(self.studio,'ass_controls',None)
        options,rows=controls['preview_options']() if controls and controls['toggle'].isChecked() else ({},set())
        if (self._cue_timeline is None or self._cue_timeline_source is not source_cues
                or self._cue_timeline_row!=row):
            from AltyaziZamanIndeksi import CueTimeline
            self._cue_timeline=CueTimeline(cues);self._cue_timeline_source=source_cues;self._cue_timeline_row=row
        entries=[(cue,dict(options) if i in rows else {}) for i,cue in self._cue_timeline.active(position)]
        self.surface.set_entries(entries,position)
        self.waveform.set_cue(cues[row] if 0<=row<len(cues) else None)

    def preview_current_cue(self):
        if not self.path:return
        cue=self.cue()
        if cue and not cue['start']<=self.player.position()<cue['end']:
            self.player.pause();self.seek(cue['start'])
        self.update_subtitle()

    def playback_changed(self,state):
        playing=state==QMediaPlayer.PlaybackState.PlayingState
        title='Duraklat' if playing else 'Oynat';self.play_button.setToolTip(title);self.play_button.setAccessibleName(title)
        self.play_button.setIcon(self.style().standardIcon(W.QStyle.StandardPixmap.SP_MediaPause if playing else W.QStyle.StandardPixmap.SP_MediaPlay))

    def media_status(self,status):
        if status==QMediaPlayer.MediaStatus.LoadedMedia:
            self.message.setText('Video hazır. Görünen altyazı Stüdyo’daki çalışma kopyasıdır.')
        elif status==QMediaPlayer.MediaStatus.EndOfMedia:self.play_until=None

    def failed(self,error,text):
        self.play_until=None;self.message.setText('Video açılamadı: '+text+' Başka bir video deneyin.');self.player.pause()

    def toggle(self):
        if not self.path:self.open_video();return
        self.play_until=None
        if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:self.player.pause()
        else:self.player.play()

    def seek_cue(self,direction):
        if self.path is None:return
        position=self.player.position();starts=sorted({cue['start'] for cue in self.studio.cues})
        candidates=[value for value in starts if value<position-20] if direction<0 else [value for value in starts if value>position+20]
        self.seek((max(candidates) if direction<0 else min(candidates)) if candidates else (0 if direction<0 else self.player.duration()))

    def seek(self,value):
        self.play_until=None;self.player.setPosition(max(0,min(value,self.player.duration())));self.update_subtitle()

    def cue(self):
        if not self.path or not 0<=self.studio.active_row<len(self.studio.cues):
            self.message.setText('Önce video açın ve bir altyazı satırı seçin.');return None
        try:return self.studio.editor_value()
        except ValueError:self.message.setText('Satırın başlangıç ve bitiş zamanını kontrol edin.');return None

    def jump_to_cue(self):
        cue=self.cue()
        if cue:
            self.seek(cue['start'])
            self.play_until=None
            self.player.play()

    def play_cue(self):
        cue=self.cue()
        if cue:
            self.seek(cue['start']);self.play_until=cue['end'];self.player.play()

    def capture_time(self,field):
        if not self.path or self.studio.active_row<0:return
        getattr(self.studio,field).setText(stamp(self.player.position()))

    def _wave_view(self,*_):
        wave=self.waveform.wave
        if not wave:return
        zoom=self.wave_zoom.value()
        window=max(1,wave.duration_ms//zoom)
        self.waveform.set_view(zoom,round((wave.duration_ms-window)*self.wave_pan.value()/1000))

    def generate_waveform(self):
        if not self.path:
            self.message.setText('Önce video açın.');return
        from SesDalgaFormu import extract_waveform
        video=self.path;self._wave_generation+=1;generation=self._wave_generation
        self.wave_button.setEnabled(False)
        self.message.setText('Ses dalga formu arka planda hazırlanıyor…')
        def complete(wave):
            if generation!=self._wave_generation or self.path!=video:return
            self.waveform.set_wave(wave);self._wave_view();self.wave_button.setEnabled(True)
            self.message.setText('Dalga formu hazır. Başlangıç/bitiş işaretçisini sürüklemek yalnızca öneri oluşturur.')
        def work(cancel,progress):
            return extract_waveform(video,cancel,
                                    lambda pct:progress('Dalga formu: %{} tamamlandı'.format(pct)))
        try:
            started=self.studio.owner.run_task(work,complete)
            if started is False:
                self.wave_button.setEnabled(True)
                self.message.setText('Başka bir işlem sürüyor. Analiz başlatılmadı.')
            elif getattr(self.studio.owner, '_task', None) is not None:
                self.studio.owner._task.finished.connect(self._restore_wave_button)
        except Exception:
            self.wave_button.setEnabled(True)
            raise

    def _restore_wave_button(self):
        self.wave_button.setEnabled(True)

    def _wave_boundary(self,boundary,time_ms):
        from SesDalgaFormu import propose_boundary
        if not self.path or self.studio.active_row<0:return
        try:
            original=self.studio.editor_value()
            proposed=propose_boundary(original,boundary,time_ms,self.waveform.wave.duration_ms)
        except (ValueError,AttributeError) as exc:
            self.message.setText('Zaman önerisi geçersiz: '+str(exc));return
        if proposed==original:return
        from AltyaziMotoru import stamp
        field='Başlangıç' if boundary=='start' else 'Bitiş'
        before=stamp(original[boundary]);after=stamp(proposed[boundary])
        choice=W.QMessageBox.question(self,'Zaman değişikliğini önizle',
            field+': '+before+' → '+after+'\n\nYalnızca satır editörüne aktarılsın mı?\nKaydetmek için ayrıca Satırı güncelle düğmesine basın.',
            W.QMessageBox.StandardButton.Yes|W.QMessageBox.StandardButton.No,
            W.QMessageBox.StandardButton.No)
        if choice==W.QMessageBox.StandardButton.Yes:
            getattr(self.studio,boundary).setText(after)
            self.message.setText('Yeni zaman editöre aktarıldı. Satırı güncelle ile onaylayabilirsiniz.')

    def hide_preview(self):
        self.player.pause();self.body.hide();self.collapse_button.hide()
        if hasattr(self.studio,'workbench'):self.studio.workbench.fit_preview(getattr(self,'reference_compact',False))

    def remove_video(self):
        if self.path is None:return
        self.release()
        self.hide_preview()
        if hasattr(self.studio,'workbench'):self.studio.workbench.fit_preview(getattr(self,'reference_compact',False))

    def release(self):
        self._wave_generation+=1;self.wave_button.setEnabled(True);self.waveform.set_wave(None);self.play_until=None;self.player.stop();self.player.setSource(C.QUrl());self.path=None
        self.surface.frame=G.QImage();self.surface.set_subtitle('');self.surface.update();self.filename.setText('Video seçilmedi')
        if hasattr(self.studio,'remove_video_button'):self.studio.remove_video_button.setEnabled(False)
