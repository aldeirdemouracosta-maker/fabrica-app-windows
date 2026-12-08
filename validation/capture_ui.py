"""Capture the main window with temporary settings and no AI network calls."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sys
from pathlib import Path
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase
import app.ui.main_window as module


def main():
    target = Path(sys.argv[1]).resolve()
    app = QApplication([])
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for name in ("segoeui.ttf", "seguisb.ttf", "segoeuib.ttf", "seguisym.ttf"):
        if (fonts / name).exists():
            QFontDatabase.addApplicationFont(str(fonts / name))
    with tempfile.TemporaryDirectory() as folder:
        os.environ["FABRICA_HOME"] = str(Path(folder) / "home")
        with patch.object(module, "__file__", str(Path(folder) / "app/ui/main_window.py")), \
             patch.object(module.MainWindow, "_show_onboarding_if_needed", lambda s: None), \
             patch.object(module.MainWindow, "_restore_previous_session", lambda s: None):
            window = module.MainWindow()
            window.timer.stop()
            if len(sys.argv) > 3:
                window.resize(int(sys.argv[2]), int(sys.argv[3]))
            if len(sys.argv) > 4 and sys.argv[4] == "light":
                window.toggle_theme()
            window.show()
            app.processEvents()
            if not window.grab().save(str(target)):
                raise RuntimeError(f"Failed to save {target}")
            print(f"Screenshot: {target}; size: {window.width()}x{window.height()}")
            window.close()


if __name__ == "__main__":
    main()
