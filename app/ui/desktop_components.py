"""Native desktop components for the reference-based Fábrica workspace."""
from pathlib import Path
from PySide6.QtCore import Qt, QRectF, QSize
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QLinearGradient, QFont, QIcon
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFrame, QWidget, QStyle, QPushButton, QSizePolicy

ASSETS = Path(__file__).resolve().parent / "assets"
_ICONS = {}


def icon(widget, name):
    mapping = {
        "SP_DirHomeIcon": "home", "SP_FileIcon": "document",
        "SP_DialogApplyButton": "shield_checkmark", "SP_ComputerIcon": "bot",
        "SP_FileDialogContentsView": "image", "SP_DriveHDIcon": "shield_lock",
        "SP_FileDialogInfoView": "document_edit", "SP_FileDialogDetailedView": "code",
        "SP_DialogYesButton": "checkmark_circle", "SP_DirIcon": "folder",
        "SP_DialogOpenButton": "folder_open", "SP_BrowserReload": "arrow_clockwise",
        "SP_DialogResetButton": "weather_moon", "SP_DialogHelpButton": "question_circle",
        "SP_ArrowForward": "send",
    }
    path = ASSETS / "fluent" / f"{mapping.get(name, name)}.svg"
    if path.is_file():
        if str(path) in _ICONS:
            return _ICONS[str(path)]
        image = QPixmap(40, 40)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        QSvgRenderer(str(path)).render(painter)
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(image.rect(), QColor("#30bfe9"))
        painter.end()
        result = QIcon(image)
        _ICONS[str(path)] = result
        return result
    return widget.style().standardIcon(getattr(QStyle.StandardPixmap, name))


def reference_asset(rect):
    """Display the supplied brand artwork without redrawing or regenerating it."""
    return QPixmap(str(ASSETS / "reference-source.png")).copy(*rect)


def apply_windows_chrome(widget, dark=True):
    """Request native dark titlebar and Windows 11 corners when supported by DWM."""
    import sys
    from PySide6.QtGui import QGuiApplication
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return
    try:
        import ctypes
        hwnd = ctypes.c_void_p(int(widget.winId()))
        dark_value = ctypes.c_int(bool(dark))
        corners = ctypes.c_int(2)
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_value), ctypes.sizeof(dark_value))
        dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corners), ctypes.sizeof(corners))
    except (AttributeError, OSError):
        pass


def button(text, callback, parent=None, stock=None, name=None, tip=None):
    item = QPushButton(text, parent)
    item.setCursor(Qt.PointingHandCursor)
    if stock:
        item.setIcon(icon(item, stock))
        item.setIconSize(QSize(16, 16))
    if name:
        item.setObjectName(name)
    item.setToolTip(tip or text)
    item.setAccessibleName(text)
    item.clicked.connect(callback)
    return item


class HeroBanner(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("hero")
        self.image = QPixmap(str(ASSETS / "hero-workshop.png"))
        self.setMinimumHeight(220)
        self.setMaximumHeight(310)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.image.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        from PySide6.QtGui import QPainterPath
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        painter.setClipPath(clip)
        image = self.image.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        painter.drawPixmap((self.width() - image.width()) // 2, 0, image)
        shade = QLinearGradient(0, 0, self.width() * .76, 0)
        shade.setColorAt(0, QColor(1, 12, 20, 235))
        shade.setColorAt(.58, QColor(1, 12, 20, 155))
        shade.setColorAt(1, QColor(1, 12, 20, 0))
        painter.fillRect(self.rect(), shade)


class CompletionRing(QWidget):
    """Actual progress rendered as a circular meter, never a fixed score."""
    def __init__(self):
        super().__init__()
        self._value = 0
        self._format = "Aguardando gates"
        self.setFixedSize(88, 88)
        self.setAccessibleName("Conclusão dos gates")

    def setValue(self, value):
        self._value = max(0, min(100, int(value)))
        self.setAccessibleDescription(f"{self._value}% — {self._format}")
        self.update()

    def value(self):
        return self._value

    def setFormat(self, text):
        self._format = text
        self.setToolTip(text)
        self.setAccessibleDescription(f"{self._value}% — {text}")
        self.update()

    def format(self):
        return self._format

    def paintEvent(self, event):
        painter = QPainter(self)
        light = getattr(self.window(), "light_theme", False)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(8, 8, 72, 72)
        painter.setPen(QPen(QColor("#c9d9e4" if light else "#203947"), 6))
        painter.drawEllipse(rect)
        painter.setPen(QPen(QColor("#00d99b"), 6, Qt.SolidLine, Qt.RoundCap))
        painter.drawArc(rect, 90 * 16, -round(self._value * 3.6 * 16))
        painter.setPen(QColor("#244058" if light else "#c7dce9"))
        painter.setFont(QFont("Segoe UI", 20, QFont.DemiBold))
        painter.drawText(QRectF(0, 18, 88, 42), Qt.AlignCenter, str(self._value))
        painter.setPen(QColor("#506a7e" if light else "#8da6b8"))
        painter.setFont(QFont("Segoe UI", 8))
        painter.drawText(QRectF(0, 52, 88, 22), Qt.AlignCenter, "/ 100")
