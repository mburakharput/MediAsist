"""Compact playback speed menu; only the in-memory media player is affected."""
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W


def install(panel, bar):
    button=W.QToolButton(panel); button.setAccessibleName('Video çalma hızı')
    button.setToolTip('Çalma hızı: yavaşlat veya hızlandır'); button.setPopupMode(W.QToolButton.ToolButtonPopupMode.InstantPopup)
    button.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    pix=G.QPixmap(24,24);pix.fill(C.Qt.GlobalColor.transparent)
    painter=G.QPainter(pix);painter.setRenderHint(G.QPainter.RenderHint.Antialiasing)
    painter.setPen(G.QPen(panel.palette().color(G.QPalette.ColorRole.WindowText),2))
    painter.drawArc(C.QRectF(3,4,18,18),30*16,120*16);painter.drawLine(12,15,17,8);painter.drawEllipse(C.QPointF(12,15),1,1);painter.end()
    button.setIcon(G.QIcon(pix));bar.addWidget(button)
    menu=W.QMenu(button);action=W.QWidgetAction(menu);body=W.QWidget();layout=W.QVBoxLayout(body)
    layout.addWidget(W.QLabel('Çalma hızı'));value=W.QLabel('1.00×');value.setAlignment(C.Qt.AlignmentFlag.AlignCenter);layout.addWidget(value)
    row=W.QHBoxLayout();minus=W.QToolButton();minus.setText('−');minus.setAccessibleName('Videoyu yavaşlat')
    plus=W.QToolButton();plus.setText('+');plus.setAccessibleName('Videoyu hızlandır')
    slider=W.QSlider(C.Qt.Orientation.Horizontal);slider.setRange(25,300);slider.setSingleStep(5);slider.setPageStep(25);slider.setValue(100);slider.setMinimumWidth(180);slider.setAccessibleName('Çalma hızı yüzde')
    row.addWidget(minus);row.addWidget(slider,1);row.addWidget(plus);layout.addLayout(row)
    presets=W.QGridLayout();panel.speed_presets={}
    for i,rate in enumerate((0.5,0.75,1.0,1.25,1.5,2.0,3.0)):
        control=W.QPushButton(f'{rate:g}×');control.clicked.connect(lambda checked=False,rate=rate:slider.setValue(round(rate*100)))
        presets.addWidget(control,i//4,i%4);panel.speed_presets[rate]=control
    layout.addLayout(presets)
    normal=W.QPushButton('Normal hız · 1×');normal.clicked.connect(lambda:slider.setValue(100));layout.addWidget(normal)
    action.setDefaultWidget(body);menu.addAction(action);button.setMenu(menu)
    def change(number):
        rate=number/100;label=f'{rate:g}×'
        if panel.speed.findText(label)<0:panel.speed.addItem(label)
        panel.speed.setCurrentText(label)
        value.setText(f'{rate:.2f}×');button.setText(label);button.setToolTip(f'Çalma hızı: {rate:.2f}×')
    def sync(text):
        number=round(float(text.rstrip('×'))*100)
        slider.blockSignals(True);slider.setValue(number);slider.blockSignals(False)
        value.setText(f'{number/100:.2f}×');button.setText(f'{number/100:g}×')
    slider.valueChanged.connect(change);panel.speed.currentTextChanged.connect(sync)
    minus.clicked.connect(lambda:slider.setValue(slider.value()-5));plus.clicked.connect(lambda:slider.setValue(slider.value()+5))
    panel.speed.setParent(panel);panel.speed.hide();sync(panel.speed.currentText())
    panel.speed_button=button;panel.speed_slider=slider;panel.speed_minus=minus;panel.speed_plus=plus;panel.speed_normal=normal;panel.speed_value=value
    return button
