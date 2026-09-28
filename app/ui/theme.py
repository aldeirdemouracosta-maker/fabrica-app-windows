STYLE = """
QMainWindow, QWidget {
    background: #06131b;
    color: #d8e8f3;
    font-family: "Segoe UI";
    font-size: 10pt;
}
QFrame#panel {
    background: #081c27;
    border: 1px solid #124861;
    border-radius: 10px;
}
QFrame#hero {
    background: #0a2230;
    border: 1px solid #176080;
    border-radius: 12px;
}
QPushButton {
    background: #0a2737;
    color: #e5f7ff;
    border: 1px solid #0caee8;
    border-radius: 7px;
    padding: 9px 14px;
}
QPushButton:hover { background: #0d3850; border: 1px solid #38d6ff; }
QPushButton:pressed { background: #07506c; }
QPushButton#primary { background: #008fc9; font-weight: 700; }
QLabel#title { font-size: 24pt; font-weight: 800; color: #effaff; }
QLabel#accent { color: #00e1ff; font-weight: 700; }
QLabel#ok { color: #12efaa; font-weight: 700; }
QPlainTextEdit, QTextEdit, QLineEdit, QTreeWidget {
    background: #041018;
    border: 1px solid #134a62;
    border-radius: 6px;
    color: #cfeaf6;
    selection-background-color: #087da8;
}
QTabWidget::pane { border: 1px solid #134a62; background: #06131b; }
QTabBar::tab { background: #081c27; padding: 8px 16px; border: 1px solid #134a62; }
QTabBar::tab:selected { background: #0b3144; color: #39dfff; }
QProgressBar {
    border: 1px solid #176080;
    border-radius: 7px;
    text-align: center;
    background: #041018;
}
QProgressBar::chunk { background: #00c99a; border-radius: 6px; }
"""
