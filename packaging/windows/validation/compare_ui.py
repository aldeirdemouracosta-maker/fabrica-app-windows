"""Create a side-by-side evidence board without changing source assets."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sys
from pathlib import Path
from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QImage, QPainter, QColor, QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

app = QApplication([])
font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/segoeui.ttf"
if font.exists():
    QFontDatabase.addApplicationFont(str(font))
source, rendered = QImage(sys.argv[1]), QImage(sys.argv[2])
if source.isNull() or rendered.isNull():
    raise RuntimeError("Both comparison images must exist")
if source.size() != rendered.size():
    raise RuntimeError("Capture the same viewport before comparing")
w, h = source.width(), source.height()
board = QImage(w * 2, h + 34, QImage.Format_ARGB32)
board.fill(QColor("#101b25"))
painter = QPainter(board)
painter.setFont(QFont("Segoe UI", 11))
painter.setPen(QColor("white"))
painter.drawText(QRect(10, 0, w - 10, 34), Qt.AlignVCenter, "REFERÊNCIA DO USUÁRIO")
painter.drawText(QRect(w + 10, 0, w - 10, 34), Qt.AlignVCenter, "IMPLEMENTAÇÃO NATIVA — ESTADO SEM PROJETO")
painter.drawImage(0, 34, source)
painter.drawImage(w, 34, rendered)
painter.end()
if not board.save(sys.argv[3]):
    raise RuntimeError("Could not save comparison")
print(sys.argv[3])
