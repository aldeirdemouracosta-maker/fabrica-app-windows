import sys
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from app.ui.main_window import MainWindow

def _install_exception_hook():
    def hook(exc_type, exc, tb):
        import traceback
        traceback.print_exception(exc_type, exc, tb)
    sys.excepthook = hook

def main():
    _install_exception_hook()
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("FÁBRICA - APP")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
