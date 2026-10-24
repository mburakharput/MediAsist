"""All automated UI tests use private settings; never the user's profile."""
import atexit
import tempfile
from pathlib import Path
from unittest.mock import patch
import UygulamaAyarlari
tempfile.tempdir=str(Path(__file__).resolve().parent)
_folder=tempfile.TemporaryDirectory(prefix='mediasist_tests_')
UygulamaAyarlari.SETTINGS_FILE=Path(_folder.name)/'Ayarlar'/'uygulama.json'
atexit.register(_folder.cleanup)
def drain(window):
    import time
    from PySide6.QtWidgets import QApplication
    deadline=time.monotonic()+15
    while window._task is not None and time.monotonic()<deadline:
        QApplication.processEvents();time.sleep(.002)
    QApplication.processEvents()
    assert window._task is None,'İşçi tamamlanmadı'


import unittest
_original_run=unittest.TestCase.run
def _run(self,*args,**kwargs):
    import KolayAdlandirici
    KolayAdlandirici._TVMAZE_CACHE.clear()
    return _original_run(self,*args,**kwargs)
unittest.TestCase.run=_run
