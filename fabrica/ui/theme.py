"""Tema escuro com destaques em azul-neon, seguindo o mockup aprovado (docs/mockup_reference.png)."""

from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"

BG = "#06111b"
PANEL = "#0a1a28"
PANEL_2 = "#0d2233"
BORDER = "#14405a"
ACCENT = "#22b8ff"
ACCENT_2 = "#1277d6"
GREEN = "#16e0a0"
YELLOW = "#ffc445"
RED = "#ff5a5f"
TEXT = "#d9f1ff"
MUTED = "#7fa6bb"

STATUS_COLORS = {"PASS": GREEN, "OK": GREEN, "ATIVO": GREEN, "FAIL": RED, "SKIP": MUTED,
                 "N/A": MUTED, "PENDENTE": YELLOW, "ATENÇÃO": YELLOW, "DESLIGADO": YELLOW}

STYLE = f"""
QWidget {{ background: {BG}; color: {TEXT}; font-family: "Segoe UI"; font-size: 10pt; }}
QToolTip {{ background: {PANEL_2}; color: {TEXT}; border: 1px solid {BORDER}; }}
QFrame#card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 10px; }}
QFrame#card QLabel, QFrame#card QCheckBox, QFrame#card ScoreRing, QFrame#card StatusRow {{ background: transparent; }}
QFrame#header QLabel, QFrame#sidebar QLabel, QFrame#statusbar QLabel {{ background: transparent; }}
QFrame#header, QFrame#sidebar, QFrame#statusbar {{ background: #071725; border: none; }}
QFrame#header {{ border-bottom: 1px solid {BORDER}; }}
QFrame#statusbar {{ border-top: 1px solid {BORDER}; }}
QFrame#sidebar {{ border-right: 1px solid {BORDER}; }}
QLabel#cardTitle {{ color: {TEXT}; font-weight: 700; letter-spacing: 0.5px; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#big {{ font-size: 20pt; font-weight: 700; }}
QLabel#brand {{ color: {ACCENT}; font-size: 20pt; font-weight: 800; letter-spacing: 1px; }}
QLabel#brandSub {{ color: {ACCENT}; font-size: 8pt; letter-spacing: 1.5px; }}
QLabel#tagline {{ color: {MUTED}; font-size: 8pt; letter-spacing: 1.5px; }}
QLabel#pageTitle {{ font-size: 16pt; font-weight: 700; }}
QPushButton {{ background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 7px; padding: 8px 14px; color: {TEXT}; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #4d6b7d; border-color: #10304a; }}
QPushButton#primary {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {ACCENT_2}, stop:1 {ACCENT});
    border: none; color: white; font-weight: 700; padding: 11px 22px; }}
QPushButton#outline {{ background: rgba(6,17,27,160); border: 1px solid {ACCENT}; font-weight: 700; padding: 10px 20px; }}
QPushButton#danger {{ background: #5a1d24; border-color: {RED}; }}
QPushButton#action {{ text-align: left; padding: 9px 12px; background: #0b2437; border-color: #1a557a; }}
QPushButton#nav {{ text-align: left; padding: 10px 14px; border: none; border-radius: 8px; background: transparent; font-size: 10.5pt; }}
QPushButton#nav:hover {{ background: #0d2436; }}
QPushButton#nav:checked {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0f4f7e, stop:1 #0b2a44);
    border-left: 3px solid {ACCENT}; font-weight: 700; }}
QPushButton#icon {{ background: transparent; border: none; padding: 4px 8px; color: {TEXT}; }}
QPushButton#icon:hover {{ color: {ACCENT}; }}
QPushButton#tile {{ background: #0b2437; border: 1px solid #1a557a; border-radius: 9px; padding: 6px 2px;
    font-size: 8.5pt; min-height: 44px; }}
QPushButton#tile:hover {{ border-color: {ACCENT}; background: #0e2d45; }}
QPushButton#chip {{ text-align: left; background: rgba(34,184,255,18); border: 1px solid #1a6a99; border-radius: 11px;
    padding: 3px 10px; color: {TEXT}; }}
QPushButton#chip:hover {{ border-color: {ACCENT}; }}
QPushButton#yes {{ background: #0f4d3a; border: 1px solid {GREEN}; font-weight: 700; }}
QFrame#failBox {{ background: #2a1016; border: 1px solid {RED}; border-radius: 8px; }}
QFrame#failBox QLabel {{ background: transparent; }}
QPushButton#send {{ background: {ACCENT_2}; border: none; font-size: 14pt; padding: 6px 12px; }}
QLineEdit, QPlainTextEdit, QTextBrowser, QListWidget, QTreeView, QTableWidget, QComboBox, QDoubleSpinBox {{
    background: #081623; border: 1px solid {BORDER}; border-radius: 7px; padding: 5px;
    selection-background-color: #174a6e; }}
QPlainTextEdit#console {{ font-family: Consolas, "Cascadia Mono", monospace; font-size: 9.5pt; }}
QPlainTextEdit#code {{ font-family: Consolas, "Cascadia Mono", monospace; font-size: 10pt; }}
QTreeView {{ border: none; }}
QTreeView::item:hover, QListWidget::item:hover {{ background: #0d2436; }}
QTreeView::item:selected, QListWidget::item:selected {{ background: #174a6e; }}
QHeaderView::section {{ background: {PANEL}; color: {MUTED}; border: none; padding: 5px; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 8px 14px; border: none; font-weight: 600; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; }}
QScrollArea#pageScroll, QScrollArea#pageScroll > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: #16405c; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: #16405c; border-radius: 5px; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 14px; padding-top: 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; color: {MUTED}; }}
QProgressBar {{ background: #081623; border: 1px solid {BORDER}; border-radius: 5px; height: 8px; text-align: center; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}
"""
