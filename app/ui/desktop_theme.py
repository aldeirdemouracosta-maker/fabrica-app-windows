"""Shared desktop tokens for native widgets and dialogs."""
STYLE = """
QWidget { background-color:#03111a; color:#b9ccda; font-family:"Segoe UI"; font-size:9pt; }
QMainWindow, QDialog { background-color:#020c13; }
QLabel { background:transparent; border:0; }
QFrame#panel, QFrame#sidebar, QFrame#assistant, QFrame#activity {
 background-color:#04151f; border:1px solid #173c50; border-radius:8px; }
QFrame#topbar { background-color:#04121b; border:0; border-bottom:1px solid #16485c; }
QFrame#statusbar { background-color:#03121c; border-top:1px solid #163447; }
QFrame#hero { background-color:#051b29; border:1px solid #21556a; border-radius:8px; }
QLabel#brand { color:#3bd4f4; font-size:17pt; font-weight:700; letter-spacing:1px; }
QLabel#brandCaption { color:#47b4cf; font-size:7pt; letter-spacing:1px; }
QLabel#title { color:#d5e8f7; font-size:20pt; font-weight:700; }
QLabel#accent { color:#25c9e8; font-size:9pt; font-weight:600; }
QLabel#panelTitle { color:#d3e1eb; font-size:8pt; font-weight:600; }
QLabel#muted { color:#8ca4b6; font-size:8pt; }
QLabel#ok { color:#00dd9a; font-weight:600; }
QPushButton { background-color:#062035; border:1px solid #154566; border-radius:5px;
 color:#c9dce9; padding:6px 9px; min-height:20px; }
QPushButton:hover { background-color:#0a3550; border-color:#20bce8; color:#ffffff; }
QPushButton:pressed { background-color:#074468; }
QPushButton:focus { border:1px solid #70e6ff; }
QPushButton:disabled { color:#597180; border-color:#152e3d; background-color:#071720; }
QPushButton#primary { background-color:#0075b8; border:1px solid #15b9f0; color:white; font-weight:600; }
QPushButton#nav { background:transparent; border:1px solid transparent; text-align:left;
 padding:8px 10px; min-height:20px; }
QPushButton#nav:checked { background-color:#07476b; border-color:#00b6ef; color:#ffffff; }
QPushButton#topAction { background:transparent; border-color:transparent; padding:4px 8px; }
QPushButton#topAction:hover { border-color:#15506c; background-color:#0a2638; }
QPushButton#small { padding:2px 6px; min-height:18px; font-size:8pt; }
QPlainTextEdit, QTextEdit, QTextBrowser, QLineEdit, QTreeWidget, QListWidget, QComboBox,
QSpinBox, QDoubleSpinBox { background-color:#03131e; border:1px solid #163b50;
 border-radius:5px; color:#bfcedc; selection-background-color:#07547e; padding:4px; }
QPlainTextEdit#terminal { font-family:"Consolas"; font-size:8pt; color:#a6d7e6; }
QLineEdit:focus, QPlainTextEdit:focus { border-color:#2597bd; }
QTreeWidget { border:0; padding:0; font-size:8pt; }
QTreeWidget::item { height:22px; }
QTreeWidget::item:hover { background:#0a2c41; }
QTreeWidget::item:selected { background:#0b4866; }
QTabWidget::pane { border:1px solid #164158; border-radius:5px; background:#03121b; }
QTabBar::tab { background:#03131e; color:#93a9ba; padding:8px 9px; font-size:7pt;
 border-right:1px solid #17384a; min-height:18px; }
QTabBar::tab:selected { background:#08283c; color:#28d3f3; border-bottom:2px solid #16b8e3; }
QTabBar::tab:hover { color:#e4f5ff; background:#0a2f44; }
QPlainTextEdit#codeEditor { background:#03131e; color:#bfcedc; }
QSplitter::handle { background:#031019; width:5px; height:5px; }
QSplitter::handle:hover { background:#1584b0; }
QScrollArea { border:0; }
QScrollBar:vertical { background:#03111a; width:7px; margin:0; }
QScrollBar::handle:vertical { background:#294d64; border-radius:3px; min-height:20px; }
QScrollBar:horizontal { background:#03111a; height:7px; }
QScrollBar::handle:horizontal { background:#294d64; min-width:20px; }
QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; }
QMenu { background:#082032; border:1px solid #23506a; padding:6px; border-radius:7px; }
QMenu::item { padding:7px 28px 7px 12px; border-radius:4px; }
QMenu::item:selected { background:#0d5175; color:white; }
QMenu::separator { height:1px; background:#204052; margin:5px; }
QToolTip { background:#0b2b40; color:#e0f2ff; border:1px solid #28729a; padding:6px; }
QProgressBar { border:1px solid #17465e; border-radius:5px; text-align:center; background:#03131e; }
QProgressBar::chunk { background:#00c99a; border-radius:5px; }
QGroupBox { border:1px solid #173c50; border-radius:7px; margin-top:14px; padding:12px; }
"""
LIGHT_STYLE = STYLE
for _dark, _light in {
    "#020c13":"#edf3f8", "#03111a":"#f1f6fa", "#031019":"#e0e9f1",
    "#03121b":"#ffffff", "#03121c":"#e4eef5", "#03131e":"#ffffff",
    "#04121b":"#e4eef5", "#04151f":"#f8fbfe", "#062035":"#e3eef7",
    "#b9ccda":"#263f52", "#c9dce9":"#1c3d56", "#bfcedc":"#244058",
    "#d3e1eb":"#173f5b", "#8ca4b6":"#506a7e", "#93a9ba":"#466179",
    "#08283c":"#c9e8f6", "#082032":"#eff7fd", "#a6d7e6":"#24495d",
}.items():
    LIGHT_STYLE = LIGHT_STYLE.replace(_dark, _light)
LIGHT_STYLE += "\nQPlainTextEdit#codeEditor { background:#03131e; color:#bfcedc; }\n"
LIGHT_STYLE += """
QLabel#brand { color:#00608e; }
QLabel#brandCaption { color:#166078; }
QLabel#accent { color:#087ca6; }
QLabel#ok { color:#007849; }
QFrame#hero QLabel { color:#c7dce9; }
QFrame#hero QLabel#title { color:#d5e8f7; }
QFrame#hero QLabel#accent { color:#25c9e8; }
"""
