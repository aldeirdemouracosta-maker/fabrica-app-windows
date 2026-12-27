from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat


class DiffColors(QSyntaxHighlighter):
    def highlightBlock(self, text):
        for prefix, fg, bg in [
            (("@@", "--- ", "+++ "), "#bde3ff", "#183960"),
            ("+", "#acffd0", "#113e34"),
            ("-", "#ffd3d6", "#562438"),
        ]:
            if text.startswith(prefix):
                fmt = QTextCharFormat()
                fmt.setForeground(QColor(fg))
                fmt.setBackground(QColor(bg))
                self.setFormat(0, len(text.encode("utf-16-le")) // 2, fmt)
                return
