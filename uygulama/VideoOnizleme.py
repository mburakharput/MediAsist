"""Read-only local video playback with the Studio working-copy subtitles."""
import html
import re
from pathlib import Path
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W
from PanelWidgets import W
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput, QVideoSink
from AltyaziMotoru import stamp


def visible_text(cues, position):
    # Half-open intervals also handle overlapping and unordered SRT cues.
    return '\n'.join(c['text'] for c in cues if c['start'] <= position < c['end'])


class VideoSurface(W.QWidget):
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


class VideoPanel(W.QFrame):
    def __init__(self, studio):
        super().__init__(studio); self.setObjectName('card'); self.studio = studio
        self.path = None; self.play_until = None
        from ModernArayuz import label, button, combo
        layout = W.QVBoxLayout(self); layout.setContentsMargins(16,16,16,16); layout.setSpacing(12)
        header = W.QHBoxLayout(); header.addWidget(label('Video önizleme','section')); header.addStretch()
        header.addWidget(button('Kapat', self.hide_preview)); layout.addLayout(header)
        self.filename = label('Video seçilmedi','muted',True); layout.addWidget(self.filename)
        self.surface = VideoSurface(); layout.addWidget(self.surface,1)
        self.player = QMediaPlayer(self); self.audio = QAudioOutput(self); self.audio.setVolume(.5)
        self.player.setAudioOutput(self.audio); self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink); self.sink.videoFrameChanged.connect(self.surface.set_frame)
        self.position = W.QSlider(C.Qt.Orientation.Horizontal); self.position.setRange(0,0)
        self.position.sliderMoved.connect(self.seek); layout.addWidget(self.position)
        self.clock = label('00:00:00,000 / 00:00:00,000','muted'); layout.addWidget(self.clock)
        bar = W.QHBoxLayout(); bar.addWidget(button('−5 sn',lambda:self.seek(self.player.position()-5000)))
        self.play_button = button('Oynat', self.toggle, 'primary'); bar.addWidget(self.play_button)
        bar.addWidget(button('+5 sn',lambda:self.seek(self.player.position()+5000))); layout.addLayout(bar)
        speedbar=W.QHBoxLayout(); speedbar.addWidget(label('Hız','muted'))
        self.speed=combo(['0.5×','0.75×','1×','1.25×','1.5×','2×']);self.speed.setCurrentText('1×')
        self.speed.currentTextChanged.connect(lambda text:self.player.setPlaybackRate(float(text.rstrip('×'))));speedbar.addWidget(self.speed)
        speedbar.addWidget(label('Ses','muted'));self.volume=W.QSlider(C.Qt.Orientation.Horizontal);self.volume.setRange(0,100);self.volume.setValue(50)
        self.volume.valueChanged.connect(lambda value:self.audio.setVolume(value/100));speedbar.addWidget(self.volume);layout.addLayout(speedbar)
        selected=W.QHBoxLayout();selected.addWidget(button('Satıra git',self.jump_to_cue));selected.addWidget(button('Satırı oynat',self.play_cue));layout.addLayout(selected)
        capture=W.QHBoxLayout();capture.addWidget(button('Başlangıcı al',lambda:self.capture_time('start')));capture.addWidget(button('Bitişi al',lambda:self.capture_time('end')));layout.addLayout(capture)
        layout.addWidget(label('Başlangıcı / bitişi al, video zamanını satır editörüne yazar. Satırı güncelle ile onaylayın. Kaynak video değiştirilmez.','muted',True))
        layout.addWidget(button('Başka video aç',self.open_video))
        self.message=label('','muted',True);layout.addWidget(self.message)
        self.player.durationChanged.connect(self.duration_changed);self.player.positionChanged.connect(self.update_position)
        self.player.playbackStateChanged.connect(self.playback_changed);self.player.errorOccurred.connect(self.failed)
        self.player.mediaStatusChanged.connect(self.media_status)
        self.player.tracksChanged.connect(lambda:self.player.setActiveSubtitleTrack(-1))
        # The media clock can update less often than the video. Refresh text independently.
        self.timer=C.QTimer(self);self.timer.setInterval(60);self.timer.timeout.connect(self.update_subtitle);self.timer.start()
        self.studio.text.textChanged.connect(self.update_subtitle);self.studio.start.textChanged.connect(self.update_subtitle);self.studio.end.textChanged.connect(self.update_subtitle)
        self.setMinimumWidth(370)

    def open_video(self):
        initial=str(self.studio.path.parent) if self.studio.path else ''
        name,_=W.QFileDialog.getOpenFileName(self,'Önizleme için video seçin',initial,'Video (*.mkv *.mp4 *.avi *.m4v *.mov *.webm *.ts *.wmv);;Tüm dosyalar (*)')
        if name:
            try:self.load_path(Path(name))
            except (ValueError,OSError) as exc:self.message.setText(str(exc))

    def load_path(self,path):
        path=Path(path).resolve()
        if not path.is_file():raise ValueError('Video dosyası bulunamadı.')
        self.player.stop();self.play_until=None;self.path=path;self.surface.frame=G.QImage();self.surface.update()
        self.filename.setText(path.name);self.filename.setToolTip(str(path));self.message.setText('Video açılıyor…')
        self.player.setSource(C.QUrl.fromLocalFile(str(path)));self.show()

    def duration_changed(self,duration):
        self.position.setRange(0,min(duration,2147483647));self.update_position(self.player.position())

    def update_position(self,value):
        if not self.position.isSliderDown():self.position.setValue(min(value,2147483647))
        self.clock.setText(stamp(value)+' / '+stamp(self.player.duration()))
        if self.play_until is not None and value>=self.play_until:
            end=self.play_until;self.play_until=None;self.player.pause();self.player.setPosition(end)
        self.update_subtitle()

    def update_subtitle(self):
        if not self.path:
            self.surface.set_subtitle('');return
        position=self.player.position();cues=self.studio.cues
        row=self.studio.active_row
        if 0<=row<len(cues):
            try:
                draft=self.studio.editor_value();cues=[draft if i==row else cue for i,cue in enumerate(cues)]
            except ValueError:pass
        controls=getattr(self.studio,'ass_controls',None)
        options,rows=controls['preview_options']() if controls and controls['toggle'].isChecked() else ({},set())
        entries=[(cue,dict(options) if i in rows else {}) for i,cue in enumerate(cues) if cue['start']<=position<cue['end']]
        self.surface.set_entries(entries,position)

    def preview_current_cue(self):
        if not self.path:return
        cue=self.cue()
        if cue and not cue['start']<=self.player.position()<cue['end']:
            self.player.pause();self.seek(cue['start'])
        self.update_subtitle()

    def playback_changed(self,state):
        self.play_button.setText('Duraklat' if state==QMediaPlayer.PlaybackState.PlayingState else 'Oynat')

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

    def seek(self,value):
        self.play_until=None;self.player.setPosition(max(0,min(value,self.player.duration())));self.update_subtitle()

    def cue(self):
        if not self.path or not 0<=self.studio.active_row<len(self.studio.cues):
            self.message.setText('Önce video açın ve bir altyazı satırı seçin.');return None
        try:return self.studio.editor_value()
        except ValueError:self.message.setText('Satırın başlangıç ve bitiş zamanını kontrol edin.');return None

    def jump_to_cue(self):
        cue=self.cue()
        if cue:self.player.pause();self.seek(cue['start'])

    def play_cue(self):
        cue=self.cue()
        if cue:
            self.seek(cue['start']);self.play_until=cue['end'];self.player.play()

    def capture_time(self,field):
        if not self.path or self.studio.active_row<0:return
        getattr(self.studio,field).setText(stamp(self.player.position()))

    def hide_preview(self):
        self.release();self.hide()

    def release(self):
        self.play_until=None;self.player.stop();self.player.setSource(C.QUrl());self.path=None
        self.surface.frame=G.QImage();self.surface.set_subtitle('');self.surface.update();self.filename.setText('Video seçilmedi')
