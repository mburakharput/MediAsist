"""Shared Turkish proofing action for the active subtitle editor."""
from pathlib import Path
from PySide6 import QtWidgets as W
from ModernArayuz import button

def install(window):
    workspace=window.studio_workspace
    control=button('Türkçe denetimi ▾',lambda:None)
    control.setToolTip('Etkin altyazıyı dahili denetimle veya Word ile incele.')
    menu=W.QMenu(control)
    menu.addAction('Dahili Türkçe denetimi',lambda:review_active(window,False))
    menu.addAction('Word ile Türkçe denetimi',lambda:review_active(window,True))
    control.setMenu(menu)
    # QToolButton is not required: QPushButton supports pop-up QMenu.
    window.studio.file_bar.insertWidget(len(window.studio.file_bar.controls),control)
    window.studio_turkish_check_button=control

def review_active(window,use_word):
    workspace=window.studio_workspace
    page=workspace.active
    if page.path is None:
        W.QMessageBox.information(window,'Türkçe denetimi','Önce bir altyazı dosyası seçin.')
        return
    if page.is_dirty():
        W.QMessageBox.information(window,'Türkçe denetimi','Kaydedilmemiş değişiklikler var. Denetimden önce altyazıyı kaydedin.')
        return
    if getattr(page,'sub_origin',None) or getattr(page,'embedded_origin',None):
        W.QMessageBox.information(window,'Türkçe denetimi','Arşivden veya videodan açılan çalışma kopyasını önce SRT olarak kaydedin.')
        return
    review=page.review_panel
    review.show()
    if use_word:review.begin_word([str(page.path)])
    else:
        def work(cancel,progress):
            from OnarmaOnizleme import Review
            progress('Türkçe denetimi: '+Path(page.path).name)
            return Review.load(page.path)
        window.run_task(work,lambda result:review.replace([result]) if result else None)
