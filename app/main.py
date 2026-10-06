import sys
from pathlib import Path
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
    # "fabrica <pasta>" abre o projeto direto.
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args and Path(args[0]).expanduser().is_dir():
        try:
            win._load_project_info(win.workspace.open_project(args[0]))
        except Exception as e:
            win.log(f"[ERRO] Não foi possível abrir {args[0]}: {e}")
    sys.exit(app.exec())
