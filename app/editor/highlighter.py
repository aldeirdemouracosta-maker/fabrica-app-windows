
from __future__ import annotations

import re
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QSyntaxHighlighter


def _fmt(color: str, bold: bool = False, italic: bool = False):
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Bold)
    if italic:
        f.setFontItalic(True)
    return f


class CodeHighlighter(QSyntaxHighlighter):
    """Realce leve para linguagens comuns, sem parser externo."""

    PY_KEYWORDS = [
        "and","as","assert","async","await","break","class","continue","def","del",
        "elif","else","except","False","finally","for","from","global","if","import",
        "in","is","lambda","None","nonlocal","not","or","pass","raise","return",
        "True","try","while","with","yield","match","case"
    ]

    CLIKE_KEYWORDS = [
        "class","public","private","protected","static","final","const","let","var",
        "function","return","if","else","for","while","switch","case","break",
        "continue","import","export","new","try","catch","throw","async","await",
        "interface","enum","struct","namespace","using","void","int","float",
        "double","bool","string","true","false","null","undefined","fn","impl",
        "pub","use","mod","crate","mut","match"
    ]

    def __init__(self, document, suffix: str):
        super().__init__(document)
        self.suffix = suffix.lower()
        self.rules = []

        keywords = self.PY_KEYWORDS if self.suffix in {".py", ".pyw"} else self.CLIKE_KEYWORDS
        kw_format = _fmt("#4fdcff", bold=True)
        for kw in keywords:
            self.rules.append((re.compile(rf"\b{re.escape(kw)}\b"), kw_format))

        self.rules += [
            (re.compile(r"\b\d+(?:\.\d+)?\b"), _fmt("#f5c26b")),
            (re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"'), _fmt("#9fe870")),
            (re.compile(r"'[^'\\]*(?:\\.[^'\\]*)*'"), _fmt("#9fe870")),
        ]

        if self.suffix in {".py", ".pyw", ".sh", ".ps1"}:
            self.rules.append((re.compile(r"#.*$"), _fmt("#718a96", italic=True)))
        else:
            self.rules.append((re.compile(r"//.*$"), _fmt("#718a96", italic=True)))

    def highlightBlock(self, text: str):
        for pattern, fmt in self.rules:
            for m in pattern.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), fmt)
