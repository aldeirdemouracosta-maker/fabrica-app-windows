from __future__ import annotations
from pathlib import Path
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QTabWidget, QMessageBox
from app.editor.widget import EditorWidget

class EditorTabs(QTabWidget):
    save_requested = Signal(object, str)
    ai_requested = Signal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTabsClosable(True)
        self.setMovable(True)
        self.tabCloseRequested.connect(self.close_tab)
        self._by_path = {}

    def open_file(self, path: Path):
        path = Path(path).resolve()
        key = str(path).lower()
        if key in self._by_path:
            widget = self._by_path[key]
            self.setCurrentWidget(widget)
            return widget
        widget = EditorWidget()
        widget.open_file(path)
        widget.save_requested.connect(self.save_requested.emit)
        widget.ai_requested.connect(self.ai_requested.emit)
        self.addTab(widget, path.name)
        self.setCurrentWidget(widget)
        self._by_path[key] = widget
        widget.editor.textChanged.connect(lambda p=path, w=widget: self._sync_title(p, w))
        return widget

    def current_editor(self):
        w = self.currentWidget()
        return w if isinstance(w, EditorWidget) else None

    def editor_for_path(self, path: Path):
        return self._by_path.get(str(Path(path).resolve()).lower())


    def open_paths(self):
        out = []
        for i in range(self.count()):
            w = self.widget(i)
            if isinstance(w, EditorWidget) and w.state:
                out.append(str(w.state.path))
        return out

    def active_path(self):
        w = self.current_editor()
        if w and w.state:
            return str(w.state.path)
        return None

    def close_tab(self, index: int):
        widget = self.widget(index)
        if not isinstance(widget, EditorWidget):
            self.removeTab(index)
            return
        state = widget.state
        if state and state.dirty:
            answer = QMessageBox.question(self, "Arquivo alterado", f"{state.path.name} possui alterações não salvas.\nFechar mesmo assim?")
            if answer != QMessageBox.Yes:
                return
        if state:
            self._by_path.pop(str(state.path.resolve()).lower(), None)
        self.removeTab(index)
        widget.deleteLater()

    def _sync_title(self, path: Path, widget: EditorWidget):
        idx = self.indexOf(widget)
        if idx >= 0:
            dirty = bool(widget.state and widget.state.dirty)
            self.setTabText(idx, path.name + (" *" if dirty else ""))

    def reload_from_disk(self) -> list[str]:
        """Recarrega abas sem alterações pendentes; fecha as de arquivos removidos.

        Devolve os nomes das abas com edições não salvas (não são tocadas).
        """
        kept_dirty = []
        for i in reversed(range(self.count())):
            w = self.widget(i)
            if not isinstance(w, EditorWidget) or not w.state:
                continue
            path = w.state.path
            if w.state.dirty:
                kept_dirty.append(path.name)
                continue
            if not path.exists():
                self._by_path.pop(str(path.resolve()).lower(), None)
                self.removeTab(i)
                w.deleteLater()
                continue
            try:
                w.open_file(path)
                self._sync_title(path, w)
            except Exception:
                pass
        return kept_dirty

    def open_file_at_line(self, path: Path, line: int, column: int = 1):
        widget = self.open_file(path)
        block = widget.editor.document().findBlockByNumber(max(0, int(line)-1))
        if block.isValid():
            cursor = widget.editor.textCursor()
            cursor.setPosition(block.position() + max(0, int(column)-1))
            widget.editor.setTextCursor(cursor)
            widget.editor.ensureCursorVisible()
        return widget
