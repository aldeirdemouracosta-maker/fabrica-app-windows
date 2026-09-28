ACCENT = "#e07a5f"

STYLE = f"""
QWidget {{ background: #16181d; color: #e6e8ee; font-family: "Segoe UI"; font-size: 10pt; }}
QMainWindow::separator {{ background: #2b2f3a; width: 1px; }}
QToolBar {{ background: #1d2027; border: none; border-bottom: 1px solid #2b2f3a; padding: 4px; spacing: 4px; }}
QToolButton {{ padding: 6px 10px; border-radius: 6px; }}
QToolButton:hover {{ background: #2a2e38; }}
QPushButton {{ background: #2a2e38; border: 1px solid #353a47; border-radius: 6px; padding: 7px 14px; }}
QPushButton:hover {{ background: #323744; }}
QPushButton:disabled {{ color: #6b7180; }}
QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QPushButton#danger {{ background: #b3443d; border-color: #b3443d; color: white; }}
QPlainTextEdit, QTextBrowser, QLineEdit, QComboBox, QDoubleSpinBox, QListWidget, QTreeView {{
    background: #1d2027; border: 1px solid #2b2f3a; border-radius: 6px; padding: 4px;
    selection-background-color: #3b4252;
}}
QTextBrowser {{ padding: 10px; }}
QHeaderView::section {{ background: #1d2027; border: none; padding: 4px; color: #9aa1b1; }}
QLabel#muted {{ color: #9aa1b1; }}
QLabel#title {{ font-size: 13pt; font-weight: 600; }}
QStatusBar {{ background: #1d2027; color: #9aa1b1; border-top: 1px solid #2b2f3a; }}
QGroupBox {{ border: 1px solid #2b2f3a; border-radius: 6px; margin-top: 12px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; color: #9aa1b1; }}
"""
