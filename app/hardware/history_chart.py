
from __future__ import annotations

from PySide6.QtGui import QPainter, QPen, QColor, QFont
from PySide6.QtCore import Qt, QPointF
from PySide6.QtWidgets import QWidget


class BenchmarkHistoryChart(QWidget):
    """Gráfico simples de tokens/s sem dependências externas."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = []
        self.labels = []
        self.setMinimumHeight(180)

    def set_history(self, history):
        self.values = [float(x.tokens_per_second) for x in history if x.tokens_per_second]
        self.labels = [x.timestamp or "" for x in history if x.tokens_per_second]
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = self.rect().adjusted(42, 16, -18, -32)

        p.setPen(QPen(QColor("#2d5060"), 1))
        p.drawRect(rect)

        if not self.values:
            p.setPen(QColor("#8aa6b1"))
            p.drawText(rect, Qt.AlignCenter, "Sem histórico de tokens/s")
            return

        vmin = min(self.values)
        vmax = max(self.values)
        if vmax <= vmin:
            vmax = vmin + 1.0

        p.setPen(QPen(QColor("#38d6ff"), 2))
        pts = []
        n = len(self.values)

        for i, value in enumerate(self.values):
            x = rect.left() if n == 1 else rect.left() + (rect.width() * i / (n - 1))
            y = rect.bottom() - ((value - vmin) / (vmax - vmin)) * rect.height()
            pts.append(QPointF(x, y))

        if len(pts) == 1:
            p.drawEllipse(pts[0], 3, 3)
        else:
            for a, b in zip(pts, pts[1:]):
                p.drawLine(a, b)
            for pt in pts:
                p.drawEllipse(pt, 2.5, 2.5)

        p.setPen(QColor("#b8d5df"))
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(4, rect.top() + 8, f"{vmax:.1f}")
        p.drawText(4, rect.bottom(), f"{vmin:.1f}")
        p.drawText(rect.left(), self.height() - 8, f"{len(self.values)} execuções")
