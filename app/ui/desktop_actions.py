"""Desktop interactions shared by the native workspace."""
from pathlib import Path
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMenu, QInputDialog, QMessageBox, QPlainTextEdit
from app.ui.desktop_shell import add_action


class DesktopActions:
    def open_games_rea(self):
        """Abre a ferramenta REA experimental, sem executar alterações binárias."""
        from app.rea.dialog import GamesREADialog
        GamesREADialog(self.current_project, self).exec()

    def open_terminal(self):
        import os
        import shutil
        import subprocess
        import sys
        entry = Path(__file__).resolve().parents[2] / "run_cli.py"
        if not entry.exists():
            QMessageBox.warning(self, "Terminal", "Instale a distribuição de terminal ao lado do aplicativo.")
            return
        python = Path(sys.executable)
        if python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        project = Path(self.current_project or self.app_root)
        command = [str(python), str(entry), "--home", str(self.app_root), "--project", str(project)]
        try:
            if os.name == "nt":
                subprocess.Popen(command, cwd=project, creationflags=subprocess.CREATE_NEW_CONSOLE)
            else:
                terminal = shutil.which("x-terminal-emulator") or shutil.which("xterm")
                if not terminal:
                    raise RuntimeError("Execute python run_cli.py no seu terminal.")
                subprocess.Popen([terminal, "-e", *command], cwd=project)
        except OSError as exc:
            QMessageBox.warning(self, "Terminal", str(exc))
        except RuntimeError as exc:
            QMessageBox.warning(self, "Terminal", str(exc))

    def invalidate_validation(self):
        self.score.setValue(0)
        self.score.setFormat("Projeto alterado — execute os gates")
        self.gate_summary.setText("Reexecutar")
        self.gate_list.setText("Projeto alterado")
        self.conclusion_details.setText("Alterações pendentes de validação.")

    def sync_change_actions(self):
        if hasattr(self, "apply_diff_btn"):
            self.apply_diff_btn.setEnabled(bool(self.current_project and self.pending_proposal))
            self.reject_diff_btn.setEnabled(bool(self.pending_proposal))
            self.rollback_btn.setEnabled(bool(self.current_project and self.last_transaction_id))
            self.apply_diff_btn.setToolTip("Aplicar proposta revisada" if self.pending_proposal else "Gere uma proposta de correção primeiro")
            self.reject_diff_btn.setToolTip("Rejeitar proposta" if self.pending_proposal else "Nenhuma proposta pendente")
            self.rollback_btn.setToolTip("Desfazer a última transação" if self.last_transaction_id else "Nenhuma transação para desfazer")

    def showEvent(self, event):
        super().showEvent(event)
        from app.ui.desktop_components import apply_windows_chrome
        apply_windows_chrome(self, not getattr(self, "light_theme", False))

    def save_current_file(self):
        editor = self.editor_tabs.current_editor()
        if editor and editor.state:
            self._save_editor_document(editor.state, editor.editor.toPlainText())

    def focus_editor_search(self):
        editor = self.editor_tabs.current_editor()
        if editor:
            self.content_tabs.setCurrentWidget(self.editor_tabs)
            editor.search.setFocus()
            editor.search.selectAll()

    def focus_assistant(self):
        self.assistant_widget.show()
        self.view_assistant_action.setChecked(True)
        self.prompt.setFocus()

    def toggle_explorer(self, checked=False):
        self.explorer_widget.setVisible(self.explorer_widget.isHidden())
        self.view_explorer_action.setChecked(not self.explorer_widget.isHidden())

    def toggle_assistant(self, checked=False):
        self.assistant_widget.setVisible(self.assistant_widget.isHidden())
        self.view_assistant_action.setChecked(not self.assistant_widget.isHidden())

    def toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def reset_layout(self):
        self.explorer_widget.show()
        self.assistant_widget.show()
        self.view_explorer_action.setChecked(True)
        self.view_assistant_action.setChecked(True)
        self.desktop_splitter.setSizes([820, 275])
        self.lower_splitter.setSizes([250, 570])

    def clear_current_output(self):
        widget = self.content_tabs.currentWidget()
        if widget is self.diff_view and self.pending_proposal:
            self.reject_pending_proposal()
        elif isinstance(widget, QPlainTextEdit):
            widget.clear()

    def show_activity_log(self):
        self.content_tabs.setCurrentWidget(self.terminal)
        self.terminal.setFocus()

    def refresh_explorer(self):
        if self.current_project:
            self._populate_tree(self.current_project)

    def _selected_project_path(self):
        item = self.tree.currentItem()
        raw = item.data(0, Qt.UserRole) if item else None
        path = Path(raw).resolve() if raw else self.current_project
        if not path or not self.current_project:
            return None
        root = Path(self.current_project).resolve()
        path = Path(path).resolve()
        return path if path == root or root in path.parents else None

    def _new_entry(self, is_directory=False):
        if not self.current_project:
            QMessageBox.information(self, "Projeto", "Abra ou importe um projeto primeiro.")
            return
        path = self._selected_project_path() or self.current_project
        folder = path if path.is_dir() else path.parent
        title = "Nova pasta" if is_directory else "Novo arquivo"
        name, accepted = QInputDialog.getText(self, title, "Nome:")
        if not accepted or not name.strip():
            return
        name = name.strip()
        invalid = '<>:"/\\|?*'
        stem = name.split(".", 1)[0].upper()
        reserved = {"CON", "PRN", "AUX", "NUL"} | {f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10)}
        if (name in (".", "..", ".fabrica", ".git") or any(c in name for c in invalid)
                or name.endswith((".", " ")) or stem in reserved):
            QMessageBox.warning(self, title, "Use um nome válido do Windows, sem separadores de caminho.")
            return
        root = Path(self.current_project).resolve()
        target = (folder / name).resolve()
        if root not in target.parents or ".fabrica" in target.relative_to(root).parts or ".git" in target.relative_to(root).parts:
            QMessageBox.warning(self, title, "O destino precisa estar dentro do projeto e fora das pastas internas.")
            return
        try:
            if is_directory:
                target.mkdir()
            else:
                with target.open("x", encoding="utf-8"):
                    pass
            self.refresh_explorer()
            self.invalidate_validation()
            if not is_directory:
                self.editor_tabs.open_file(target)
                self.content_tabs.setCurrentWidget(self.editor_tabs)
            self.log(f"[PROJETO] Criado: {target.relative_to(root)}")
        except Exception as exc:
            QMessageBox.warning(self, title, str(exc))

    def new_file(self):
        self._new_entry(False)

    def new_folder(self):
        self._new_entry(True)

    def explorer_menu(self, item=None):
        if item:
            self.tree.setCurrentItem(item)
        menu = QMenu(self)
        path = self._selected_project_path()
        open_action = add_action(menu, "Abrir no editor", self.open_selected_file)
        open_action.setEnabled(bool(path and path.is_file()))
        reveal = add_action(menu, "Abrir pasta no Windows", self.reveal_selected_path)
        reveal.setEnabled(path is not None)
        copy = add_action(menu, "Copiar caminho", self.copy_selected_path)
        copy.setEnabled(path is not None)
        menu.addSeparator()
        add_action(menu, "Novo arquivo…", self.new_file)
        add_action(menu, "Nova pasta…", self.new_folder)
        add_action(menu, "Atualizar", self.refresh_explorer)
        return menu

    def show_explorer_menu(self, position):
        self.explorer_menu(self.tree.itemAt(position)).exec(self.tree.viewport().mapToGlobal(position))

    def open_selected_file(self):
        item = self.tree.currentItem()
        if item:
            self._open_tree_item(item, 0)

    def reveal_selected_path(self):
        path = self._selected_project_path()
        if path:
            folder = path if path.is_dir() else path.parent
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                QMessageBox.warning(self, "Explorador", "Não foi possível abrir a pasta no Windows.")

    def copy_selected_path(self):
        path = self._selected_project_path()
        if path:
            QApplication.clipboard().setText(str(path))

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            path = Path(urls[0].toLocalFile())
            if path.is_dir() or (path.is_file() and path.suffix.lower() == ".zip"):
                event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) != 1 or not urls[0].isLocalFile():
            return
        if self.open_dropped_project(Path(urls[0].toLocalFile())):
            event.acceptProposedAction()

    def open_dropped_project(self, path):
        path = Path(path).resolve()
        if not path.is_dir() and (not path.is_file() or path.suffix.lower() != ".zip"):
            return False
        if self.gate_thread is not None:
            QMessageBox.information(self, "Projeto", "Aguarde ou cancele os gates antes de trocar de projeto.")
            return False
        if not self._confirm_discard_edits():
            return False
        try:
            info = self.workspace.open_project(path) if path.is_dir() else self.workspace.import_zip(path)
            self.log("[OK] Checkpoint de abertura/importação criado em .fabrica/checkpoints/")
            self._reset_project_state(info.root)
            self._load_project_info(info)
            self.navigate("Início")
            return True
        except Exception as exc:
            QMessageBox.warning(self, "Abrir projeto", str(exc))
            return False

    def _restore_desktop_layout(self, state):
        def valid_sizes(value):
            return (isinstance(value, list) and len(value) == 2
                    and all(isinstance(x, int) and x >= 0 for x in value) and sum(value) > 0)
        if valid_sizes(state.desktop_sizes):
            self.desktop_splitter.setSizes(state.desktop_sizes)
        if valid_sizes(state.explorer_sizes):
            self.lower_splitter.setSizes(state.explorer_sizes)
        self.assistant_widget.setVisible(state.assistant_visible)
        self.explorer_widget.setVisible(state.explorer_visible)
        self.view_assistant_action.setChecked(state.assistant_visible)
        self.view_explorer_action.setChecked(state.explorer_visible)
        if state.light_theme is True:
            self.toggle_theme()
