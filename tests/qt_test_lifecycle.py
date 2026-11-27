# -*- coding: utf-8 -*-
"""Qt lifetime cleanup for isolated Windows unittest processes.

Tests must not report success when Qt aborts after unittest says OK.
"""
import gc


def dispose_widget(widget):
    """Destroy a test-owned widget before QApplication, not during interpreter shutdown."""
    if widget is None:
        return
    import shiboken6
    from PySide6 import QtWidgets
    if isinstance(widget, QtWidgets.QWidget) and shiboken6.isValid(widget):
        widget.close()
        shiboken6.delete(widget)


def dispose_app(test_class):
    """Drain deferred deletes, then destroy a test-created QApplication explicitly."""
    from PySide6 import QtCore, QtWidgets
    import shiboken6
    app = getattr(test_class, 'app', None)
    if app is None:
        return
    if shiboken6.isValid(app):
        app.closeAllWindows()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
        app.processEvents()
        if getattr(test_class, '_owns_app', False):
            shiboken6.delete(app)
    test_class.app = None
    gc.collect()
