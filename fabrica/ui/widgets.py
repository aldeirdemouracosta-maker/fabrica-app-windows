"""Componentes visuais reutilizáveis: cartões, anel de pontuação, linhas de status, banner."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from fabrica.ui import theme


class Card(QFrame):
    def __init__(self, title: str = "", icon: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(14, 12, 14, 12)
        self.body.setSpacing(8)
        if title:
            head = QHBoxLayout()
            label = QLabel(f"{icon}  {title}" if icon else title)
            label.setObjectName("cardTitle")
            head.addWidget(label)
            head.addStretch()
            self.head = head
            self.body.addLayout(head)


def dot_label(text: str, color: str) -> QLabel:
    lbl = QLabel(f'<span style="color:{color}">●</span>&nbsp; {text}')
    lbl.setTextFormat(Qt.RichText)
    return lbl


class StatusRow(QWidget):
    """Linha 'item ........ STATUS' com bolinha colorida."""

    def __init__(self, name: str, status: str = "PENDENTE", parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.name = QLabel()
        self.value = QLabel()
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        lay.addWidget(self.name, 1)
        lay.addWidget(self.value)
        self._text = name
        self.set_status(status)

    def set_status(self, status: str, label: str | None = None):
        color = theme.STATUS_COLORS.get(status.upper(), theme.MUTED)
        self.name.setText(f'<span style="color:{color}">●</span>&nbsp; {self._text}')
        self.value.setText(f'<b style="color:{color}">{label or status}</b>')


class ScoreRing(QWidget):
    """Anel de pontuação 0-100 (ou '—' quando ainda não há dados)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.score: int | None = None
        self.setFixedSize(116, 116)

    def set_score(self, score: int | None):
        self.score = score
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(9, 9, self.width() - 18, self.height() - 18)
        p.setPen(QPen(QColor("#12314a"), 10))
        p.drawEllipse(rect)
        if self.score is not None:
            color = QColor(theme.GREEN if self.score >= 70 else theme.YELLOW if self.score >= 40 else theme.RED)
            pen = QPen(color, 10)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, int(-360 * 16 * self.score / 100))
        p.setPen(QColor(theme.TEXT))
        f = QFont("Segoe UI", 20, QFont.Bold)
        p.setFont(f)
        p.drawText(QRectF(0, 26, self.width(), 40), Qt.AlignCenter, "—" if self.score is None else str(self.score))
        p.setFont(QFont("Segoe UI", 9))
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(0, 62, self.width(), 24), Qt.AlignCenter, "/100")


class Banner(QFrame):
    """Banner de boas-vindas com a ilustração do mockup e os dois botões principais."""

    import_clicked = Signal()
    open_clicked = Signal()
    new_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setMinimumHeight(250)
        self.image = QPixmap(str(theme.ASSETS / "banner.png"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(4)
        hello = QLabel("BEM-VINDO À")
        hello.setStyleSheet("font-size: 17pt; font-weight: 600; background: transparent;")
        title = QLabel("FÁBRICA - APP")
        title.setStyleSheet("font-size: 30pt; font-weight: 800; background: transparent;")
        sub = QLabel("SUA FÁBRICA DE APLICATIVOS POR IA")
        sub.setStyleSheet(f"color: {theme.ACCENT}; font-size: 11pt; font-weight: 700; letter-spacing: 1px; background: transparent;")
        text = QLabel("Importe, abra ou comece um projeto: a assistente analisa, corrige, testa\n"
                      "e gera o release — trabalhando no seu projeto com segurança.")
        text.setStyleSheet("font-size: 11pt; background: transparent; margin-top: 10px;")
        for w in (hello, title, sub, text):
            lay.addWidget(w)
        lay.addStretch()
        row = QHBoxLayout()
        self.import_btn = QPushButton("📁   IMPORTAR ZIP")
        self.import_btn.setObjectName("primary")
        self.import_btn.clicked.connect(self.import_clicked)
        self.open_btn = QPushButton("🗁   ABRIR PROJETO")
        self.open_btn.setObjectName("outline")
        self.open_btn.clicked.connect(self.open_clicked)
        self.new_btn = QPushButton("✚   NOVO PROJETO")
        self.new_btn.setObjectName("outline")
        self.new_btn.clicked.connect(self.new_clicked)
        row.addWidget(self.import_btn)
        row.addWidget(self.open_btn)
        row.addWidget(self.new_btn)
        row.addStretch()
        lay.addLayout(row)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.image.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        h = self.height() - 2
        scaled = self.image.scaledToHeight(h, Qt.SmoothTransformation)
        x = max(self.width() - scaled.width() - 1, int(self.width() * 0.42))
        p.drawPixmap(x, 1, scaled)
        # Degradê para a imagem se fundir ao fundo do cartão, atrás do texto.
        grad = QLinearGradient(x, 0, x + scaled.width() * 0.45, 0)
        grad.setColorAt(0, QColor(theme.PANEL))
        grad.setColorAt(1, QColor(10, 26, 40, 0))
        p.fillRect(QRectF(x, 1, scaled.width() * 0.45, h), grad)
        p.end()
