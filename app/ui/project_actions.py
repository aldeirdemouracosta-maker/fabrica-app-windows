"""Projeto: abrir/importar, explorador, editor, sessão, DIFF, rollback e histórico.

Mixin de ``MainWindow``: usa os atributos criados em ``MainWindow.__init__``.
"""
from app.core.git_commit import commit_files, is_git_repo
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QTreeWidgetItem, QFileDialog, QMessageBox,
)

from app.core.workspace import WorkspaceError
from app.history.dialog import CheckpointHistoryDialog
from app.core.session_state import SessionState
from app.editor.document import EditorError, save_document



class ProjectActionsMixin:
    def _load_project_info(self, info):
        same_project = self.current_project is not None and Path(self.current_project) == Path(info.root)
        self.current_project = info.root
        self.project_label.setText(info.name)
        self.project_type.setText(f"Tipo detectado: {info.stack}")
        self.current_stack = info.stack
        self.project_status.setText("Status: pronto para análise")
        self.project_path.setText(f"Caminho: {info.root}")
        self.status_project.setText(f"Projeto: {info.name}")
        if same_project:
            # Mesmo projeto recarregado após mudança nos arquivos: o resultado anterior vence.
            self._mark_verification_stale("arquivos alterados")
        else:
            self.gate_summary.setText("Aguardando")
            self.gate_list.setText("Nenhum gate executado.")
            self.score.setValue(0)
            self.score.setFormat("— / 100")
            self.score_details.setText("Execute os gates para calcular.")
        self._populate_tree(info.root)

        manifests = ", ".join(info.manifests) if info.manifests else "nenhum manifesto principal"
        self.log(f"[INFO] Projeto carregado: {info.root}")
        self.log(f"[INFO] Stack: {info.stack}")
        self.log(f"[INFO] Arquivos detectados: {info.file_count}")
        self.log(f"[INFO] Manifests: {manifests}")

    def _populate_tree(self, root: Path):
        self.tree.clear()
        root_item = QTreeWidgetItem([root.name])
        root_item.setData(0, Qt.UserRole, str(root))
        self.tree.addTopLevelItem(root_item)

        item_map = {root: root_item}
        for p, _depth in self.workspace.tree_entries(root):
            parent_item = item_map.get(p.parent, root_item)
            item = QTreeWidgetItem([p.name])
            item.setData(0, Qt.UserRole, str(p))
            parent_item.addChild(item)
            if p.is_dir():
                item_map[p] = item
        root_item.setExpanded(True)

    def open_project(self):
        path = QFileDialog.getExistingDirectory(self, "Abrir projeto")
        if not path:
            return
        try:
            info = self.workspace.open_project(path)
            self._load_project_info(info)
            self.log("[OK] Checkpoint criado em .fabrica/checkpoints/ (botão Histórico).")
        except Exception as e:
            QMessageBox.critical(self, "Erro ao abrir projeto", str(e))
            self.log(f"[ERRO] {e}")

    def import_zip(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar ZIP", filter="ZIP (*.zip)")
        if not path:
            return
        try:
            self.log(f"[INFO] Importando ZIP: {path}")
            info = self.workspace.import_zip(path)
            self._load_project_info(info)
            QMessageBox.information(
                self,
                "Importação concluída",
                f"Projeto importado com segurança.\n\n{info.root}"
            )
        except WorkspaceError as e:
            QMessageBox.warning(self, "ZIP recusado", str(e))
            self.log(f"[SEGURANÇA] {e}")
        except Exception as e:
            QMessageBox.critical(self, "Falha na importação", str(e))
            self.log(f"[ERRO] {e}")

    def _open_tree_item(self, item, column):
        raw = item.data(0, Qt.UserRole)
        if not raw:
            return
        path = Path(raw)
        if not path.is_file():
            return
        try:
            self.editor_tabs.open_file(path)
            self.log(f"[EDITOR] Arquivo aberto: {path}")
        except EditorError as e:
            QMessageBox.information(self, "Editor", str(e))
        except Exception as e:
            QMessageBox.critical(self, "Editor", str(e))

    def _save_editor_document(self, state, text):
        if not self.current_project:
            return
        try:
            # checkpoint before manual save
            checkpoint = self.workspace.create_checkpoint(
                self.current_project, reason="editor-save"
            )
            save_document(state, text)
            editor = self.editor_tabs.editor_for_path(state.path)
            if editor:
                editor.mark_saved(text)
            self.log(f"[EDITOR] Arquivo salvo: {state.path}")
            self._mark_verification_stale("arquivo salvo no editor")
            self.log(f"[EDITOR] Checkpoint: {checkpoint}")
        except Exception as e:
            self.log(f"[EDITOR:ERRO] {e}")
            QMessageBox.critical(self, "Falha ao salvar", str(e))

    def apply_pending_proposal(self):
        if not self.pending_proposal or not self.current_project:
            QMessageBox.information(self, "Aplicar DIFF", "Não há proposta pendente.")
            return

        report = getattr(self.pending_proposal, "report", None)
        if report is not None and not report.can_apply:
            QMessageBox.warning(self, "Aplicar bloqueado",
                                f"Esta proposta não está pronta para aprovação ({report.state}).\n\n"
                                + report.describe())
            return

        answer = QMessageBox.question(
            self,
            "Confirmar alterações",
            "Aplicar o DIFF revisado ao projeto?\n\n"
            "Um backup transacional será criado antes da escrita."
        )
        if answer != QMessageBox.Yes:
            return

        try:
            checkpoint = self.workspace.create_checkpoint(self.current_project, reason="antes-da-ia")
            self.log(f"[HISTÓRICO] Checkpoint antes da IA: {checkpoint.name}")
            tx_id = self.agent.apply(self.current_project, self.pending_proposal)
            self.last_transaction_id = tx_id
            self.log(f"[OK] Alterações aplicadas. Transação: {tx_id}")
            self.chat.appendPlainText(
                f"IA: alterações aplicadas com backup. Transação {tx_id}. "
                "Use Rollback para desfazer."
            )
            applied = self.pending_proposal
            self.pending_proposal = None
            self._reload_project_from_disk()
            self._offer_git_commit(applied)
        except Exception as e:
            self.log(f"[ERRO] Falha ao aplicar alterações: {e}")
            QMessageBox.critical(self, "Falha ao aplicar", str(e))

    def reject_pending_proposal(self):
        self.pending_proposal = None
        self.diff_view.setPlainText("Proposta rejeitada. Nenhum arquivo foi alterado.")
        self.log("[INFO] Proposta rejeitada.")

    def rollback_last_transaction(self):
        if not self.last_transaction_id or not self.current_project:
            QMessageBox.information(self, "Rollback", "Não há transação desta sessão para desfazer.")
            return
        answer = QMessageBox.question(
            self,
            "Confirmar rollback",
            f"Desfazer a transação {self.last_transaction_id}?"
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.agent.rollback(self.current_project, self.last_transaction_id)
            self.log(f"[OK] Rollback concluído: {self.last_transaction_id}")
            self.chat.appendPlainText("IA: rollback concluído.")
            self.last_transaction_id = None
            self._reload_project_from_disk()
        except Exception as e:
            self.log(f"[ERRO] Rollback falhou: {e}")
            QMessageBox.critical(self, "Rollback falhou", str(e))

    def open_checkpoint_history(self):
        if not self.current_project:
            QMessageBox.information(self, "Histórico", "Abra ou importe um projeto primeiro.")
            return
        dlg = CheckpointHistoryDialog(self.current_project, self)
        dlg.exec()
        if dlg.restored:
            self.log("[HISTÓRICO] Projeto restaurado a partir de checkpoint.")
            self._reload_project_from_disk()

    def _reload_project_from_disk(self):
        """Atualiza explorador e editor depois de mudanças nos arquivos."""
        info = self.workspace.inspect_project(self.current_project)
        self._load_project_info(info)
        dirty = self.editor_tabs.reload_from_disk()
        if dirty:
            self.log("[EDITOR] Abas com edições não salvas não foram recarregadas: " + ", ".join(dirty))

    def _open_problem(self, problem):
        if not self.current_project:
            return
        path = (Path(self.current_project) / problem.file).resolve()
        if not path.exists():
            QMessageBox.warning(self, "Problema", f"Arquivo não encontrado: {problem.file}")
            return
        try:
            self.editor_tabs.open_file_at_line(path, problem.line, problem.column)
            self.log(f"[PROBLEMAS] Abrindo {problem.file}:{problem.line}:{problem.column}")
        except Exception as e:
            QMessageBox.warning(self, "Problema", str(e))

    def _restore_previous_session(self):
        state = self.session_store.load()
        try:
            self.resize(state.window_width, state.window_height)
        except Exception:
            pass

        if state.project_path:
            project = Path(state.project_path)
            if project.exists() and project.is_dir():
                try:
                    info = self.workspace.inspect_project(project)
                    self._load_project_info(info)
                    for raw in state.open_files or []:
                        p = Path(raw)
                        if p.exists() and p.is_file():
                            try:
                                self.editor_tabs.open_file(p)
                            except Exception:
                                pass
                    if state.active_file:
                        active = Path(state.active_file)
                        if active.exists():
                            try:
                                self.editor_tabs.open_file(active)
                            except Exception:
                                pass
                    self.log("[SESSÃO] Sessão anterior restaurada.")
                except Exception as e:
                    self.log(f"[SESSÃO] Não foi possível restaurar projeto: {e}")

    def _save_session(self):
        try:
            state = SessionState(
                project_path=str(self.current_project) if self.current_project else None,
                open_files=self.editor_tabs.open_paths() if hasattr(self, "editor_tabs") else [],
                active_file=self.editor_tabs.active_path() if hasattr(self, "editor_tabs") else None,
                window_width=self.width(),
                window_height=self.height(),
            )
            self.session_store.save(state)
        except Exception as e:
            self.log(f"[SESSÃO] Falha ao salvar sessão: {e}")

    def _mark_verification_stale(self, reason):
        """Ideia do Aether Agent: um resultado de testes só vale até o projeto mudar."""
        if self.gate_summary.text() in ("Aguardando", "Executando...") or \
                self.gate_summary.text().startswith("⚠"):
            return
        self.gate_summary.setText("⚠ Desatualizado")
        self.gate_list.setText(f"O projeto mudou ({reason}) depois da última verificação. "
                               "Rode os gates de novo.")
        self.score_details.setText("Resultado anterior — o projeto mudou desde então.")

    def _offer_git_commit(self, proposal):
        if not is_git_repo(self.current_project):
            return
        answer = QMessageBox.question(
            self, "Commit git",
            "Este projeto usa git. Criar um commit só com os arquivos alterados pela IA?\n\n"
            + "\n".join(c.path for c in proposal.changes[:15]))
        if answer != QMessageBox.Yes:
            return
        ok, msg = commit_files(self.current_project, [c.path for c in proposal.changes], proposal.summary)
        self.log(f"[GIT] {msg}")
        self.chat.appendPlainText(f"Git: {msg}")

