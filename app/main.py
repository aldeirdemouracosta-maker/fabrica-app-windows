import sys
from pathlib import Path
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt
from app.core.paths import default_paths
from app.core.single_instance import acquire_instance_lock
from app.ui.main_window import MainWindow

def _install_exception_hook():
    def hook(exc_type, exc, tb):
        import traceback
        traceback.print_exception(exc_type, exc, tb)
    sys.excepthook = hook

def main():
    _install_exception_hook()
    if "--robo" in sys.argv:
        from app.robot.ui_robot import run_robot
        sys.exit(run_robot(sys.argv[1:]))
    try:
        QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("FÁBRICA - APP")
    paths = default_paths().ensure()
    lock = acquire_instance_lock(paths.data_dir)
    if lock is None:
        QMessageBox.information(None, "Fábrica",
                                "O Fábrica já está aberto em outra janela.\n\n"
                                "Use ▧ Abrir projeto nela para trocar de projeto.")
        sys.exit(0)
    win = MainWindow(paths)
    win._instance_lock = lock  # mantém a trava enquanto a janela existir
    win.show()
    # "fabrica <pasta>" abre o projeto direto.
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args and Path(args[0]).expanduser().is_dir():
        try:
            win._load_project_info(win.workspace.open_project(args[0]))
        except Exception as e:
            win.log(f"[ERRO] Não foi possível abrir {args[0]}: {e}")
    sys.exit(app.exec())
