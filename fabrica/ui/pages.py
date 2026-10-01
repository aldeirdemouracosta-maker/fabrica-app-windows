"""
Páginas de trabalho contínuo, ligadas à janela principal (MainWindow herda desta classe):

- Agente IA: chat em tela cheia, fila de tarefas e salvar/retomar o estado do projeto;
- Pendências: tudo o que falta, com "Resolver com o agente";
- Atualizar Build: dependências (atual x mais recente, vulnerabilidades) e "peças" de
  repositórios do mundo todo, por perfil de uso;
- Análise de Segurança: segredos, código arriscado e dependências vulneráveis;
- Baixar app (ZIP).
"""

from __future__ import annotations

import html
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
    QTextBrowser, QVBoxLayout, QWidget,
)

from fabrica.core import deps as deps_mod
from fabrica.core import forges as forges_mod
from fabrica.core import pending as pending_mod
from fabrica.core import security as security_mod
from fabrica.core.state import ProjectState, QueueTask, load_state, resume_prompt, save_state
from fabrica.core.workspace import build_output, zip_folder
from fabrica.ui import theme
from fabrica.ui.widgets import Card

QUEUE_ICONS = {"pendente": ("○", theme.MUTED), "executando": ("◐", theme.ACCENT), "concluida": ("✔", theme.GREEN),
               "falhou": ("✖", theme.RED), "interrompida": ("■", theme.YELLOW)}
SEVERITY_COLORS = {"ALTA": theme.RED, "MÉDIA": theme.YELLOW, "BAIXA": theme.ACCENT}
SUGGEST_PROMPT = ("Analise o projeto e me dê sugestões priorizadas de ajustes e de novas construções: "
                  "1) correções urgentes, 2) melhorias de qualidade e desempenho, 3) funcionalidades novas que "
                  "fariam sentido, 4) ferramentas ou bibliotecas que valeria adotar. Para cada item diga o "
                  "porquê e o esforço (baixo/médio/alto). Não altere arquivos.")
RESUME_PROMPT = ("Retome o trabalho de onde paramos: revise o plano e o estado atual dos arquivos e continue "
                 "as etapas que ficaram pendentes. Se estiver tudo concluído, diga o que ainda falta para o "
                 "projeto ficar completo.")


def _item(text, color: str | None = None, data=None) -> QTableWidgetItem:
    it = QTableWidgetItem(str(text) if text is not None else "—")
    if color:
        it.setForeground(QColor(color))
    if data is not None:
        it.setData(Qt.UserRole, data)
    return it


def _table(headers: list[str], stretch: int) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.horizontalHeader().setSectionResizeMode(stretch, QHeaderView.Stretch)
    t.verticalHeader().hide()
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    return t


def _button(text: str, fn, name: str | None = None, tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
    b.clicked.connect(lambda _=False: fn())
    return b


class FeaturePages:
    """Mixin: usa self.project, self.bg, self.chat, self.submit, self.go etc. da MainWindow."""

    def _init_features(self):
        self.queue: list[QueueTask] = []
        self.queue_running = False
        self._current_task: QueueTask | None = None
        self._plan_steps: list = []
        self._saved_messages: list = []      # conversa na última tarefa concluída
        self._resume_messages: list | None = None
        self._resume_context: str | None = None
        self._state_loaded_for: Path | None = None
        self.pending_items: list[pending_mod.Pending] = []
        self.deps_found: list[deps_mod.Dependency] = []
        self.security_findings: list[security_mod.Finding] = []
        self.repos_found: list[forges_mod.Repo] = []

    # ============================================================ Agente IA (tela cheia)

    def _page_agent(self) -> QWidget:
        page, lay = self._page_shell("Agente IA", "Converse com a IA em tela cheia, monte uma fila de tarefas e "
                                                  "salve o estado para retomar depois, mesmo após desligar o PC.")
        split = QSplitter(Qt.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        card = Card("CONVERSA", "✦")
        self.chat_big = QTextBrowser()
        self.chat_big.setOpenExternalLinks(True)
        self.chat_big.setDocument(self.chat.document())   # mesma conversa do painel lateral
        card.body.addWidget(self.chat_big, 1)
        self.chips_big = QWidget()          # Sim/Não e próximos passos também em tela cheia
        self.chips_big_lay = QVBoxLayout(self.chips_big)
        self.chips_big_lay.setContentsMargins(0, 0, 0, 0)
        self.chips_big_lay.setSpacing(4)
        self.chips_big.hide()
        card.body.addWidget(self.chips_big)
        self.big_prompt = QPlainTextEdit()
        self.big_prompt.setPlaceholderText("Escreva o que a IA deve fazer, dê feedback sobre a última resposta ou "
                                           "adicione à fila...   (Ctrl+Enter envia)")
        self.big_prompt.setFixedHeight(110)
        QShortcut(QKeySequence("Ctrl+Return"), self.big_prompt, activated=self._send_big)
        card.body.addWidget(self.big_prompt)
        row = QHBoxLayout()
        self.big_send = _button("➤ Enviar", self._send_big, "primary")
        row.addWidget(self.big_send)
        row.addWidget(_button("+ Fila", self._queue_from_prompt, "outline",
                              "Adiciona à fila de tarefas: espera a vez e roda quando você processar a fila."))
        row.addWidget(_button("💡 Sugestões", lambda: self.submit(SUGGEST_PROMPT, read_only=True), None,
                              "A IA sugere ajustes e novas construções, sem alterar arquivos."))
        row.addWidget(_button("📎", self.attach_image, None,
                              "Anexar imagem: prints de tela, fotos de rascunho ou mockups vão com a próxima mensagem"))
        row.addStretch()
        self.big_stop = _button("■ Parar", self.stop, "danger")
        self.big_stop.setEnabled(False)
        row.addWidget(self.big_stop)
        card.body.addLayout(row)
        row = QHBoxLayout()
        self.attach_lbl = QLabel()
        self.attach_lbl.setWordWrap(True)
        row.addWidget(self.attach_lbl, 1)
        self.attach_clear = _button("✖ tirar anexos", self.clear_attachments)
        self.attach_clear.hide()
        row.addWidget(self.attach_clear)
        card.body.addLayout(row)
        ll.addWidget(card)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        st = Card("ESTADO DO PROJETO", "💾")
        self.state_lbl = QLabel("Nenhum estado salvo.")
        self.state_lbl.setWordWrap(True)
        st.body.addWidget(self.state_lbl)
        r = QHBoxLayout()
        self.save_state_btn = _button("💾 Salvar", self.save_project_state, "outline",
                                      "Guarda conversa, plano e fila em .fabrica/estado.json do projeto.")
        self.resume_btn = _button("▶ Retomar", self.resume_project, "primary",
                                  "Continua de onde parou: roda a fila pendente ou retoma a conversa.")
        r.addWidget(self.save_state_btn)
        r.addWidget(self.resume_btn)
        st.body.addLayout(r)
        st.body.addWidget(QLabel("<span style='color:#7fa6bb'>O estado também é salvo sozinho ao fim de cada "
                                 "tarefa e ao fechar o app.</span>", wordWrap=True))
        rl.addWidget(st)

        q = Card("FILA DE TAREFAS", "☰")
        self.queue_list = QListWidget()
        self.queue_list.setWordWrap(True)
        q.body.addWidget(self.queue_list, 1)
        r = QHBoxLayout()
        self.queue_run_btn = _button("▶ Processar fila", self.process_queue, "primary")
        self.queue_pause_btn = _button("⏸ Pausar", self.pause_queue)
        r.addWidget(self.queue_run_btn)
        r.addWidget(self.queue_pause_btn)
        q.body.addLayout(r)
        r = QHBoxLayout()
        for text, fn, tip in (("↑", lambda: self._move_task(-1), "Subir"), ("↓", lambda: self._move_task(1), "Descer"),
                              ("↻", self._retry_task, "Refazer (volta para pendente)"),
                              ("✖", self._remove_task, "Remover"),
                              ("Limpar ✔", self._clear_done, "Tira da lista as tarefas concluídas")):
            b = _button(text, fn, None, tip)
            r.addWidget(b)
        q.body.addLayout(r)
        rl.addWidget(q, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        lay.addWidget(split, 1)
        self._refresh_queue()
        return page

    def _send_big(self):
        text = self.big_prompt.toPlainText().strip()
        if not text and self.attached_images:
            text = "Veja a(s) imagem(ns) anexada(s) e me diga o que você observa e o que sugere."
        if text and self.submit(text, images=self.attached_images or None):
            self.big_prompt.clear()
            self.clear_attachments()

    def _queue_from_prompt(self):
        text = self.big_prompt.toPlainText().strip() or self.prompt.toPlainText().strip()
        if not text:
            QMessageBox.information(self, "Fila", "Escreva a tarefa na caixa de mensagem primeiro.")
            return
        self.add_to_queue([text])
        self.big_prompt.clear()

    # ------------------------------------------------------------------ fila

    def add_to_queue(self, texts: list[str]):
        if not self.project:
            QMessageBox.information(self, "Fila", "Abra um projeto primeiro.")
            return
        for t in texts:
            self.queue.append(QueueTask(t))
        self.add_activity("ok", f"{len(texts)} tarefa(s) na fila")
        self._refresh_queue()
        self.save_project_state(quiet=True)

    def process_queue(self):
        if not any(t.status == "pendente" for t in self.queue):
            QMessageBox.information(self, "Fila", "Não há tarefas pendentes na fila.")
            return
        self.queue_running = True
        self._refresh_queue()
        self._next_in_queue()

    def pause_queue(self):
        if self.queue_running:
            self.queue_running = False
            self._system("Fila pausada: a tarefa atual termina e a próxima não começa.")
            self._refresh_queue()

    def _next_in_queue(self):
        if not self.queue_running or self.thread is not None:
            return
        task = next((t for t in self.queue if t.status == "pendente"), None)
        if task is None:
            self.queue_running = False
            self._system("Fila concluída.")
            self.add_activity("ok", "Fila de tarefas concluída")
            self._refresh_queue()
            return
        task.status = "executando"
        self._current_task = task
        self._refresh_queue()
        self.save_project_state(quiet=True)
        if not self.submit(task.text):
            task.status = "pendente"
            self._current_task = None
            self.queue_running = False
            self._refresh_queue()

    def _task_finished(self, result):
        task, self._current_task = self._current_task, None
        if task is not None:
            if result.error:
                task.status, task.note = "falhou", result.error[:200]
            elif result.stopped:
                task.status, task.note = "interrompida", "parada pelo usuário"
            else:
                task.status = "concluida"
                task.note = (f"{len(result.changed_files)} arquivo(s) alterado(s)" if result.changed_files
                             else "sem alterações de arquivo")
            task.finished_at = time.time()
            if task.status != "concluida" and self.queue_running:
                self.queue_running = False
                self._system("Fila pausada porque a tarefa não terminou. Corrija e clique em ▶ Processar fila "
                             "(use ↻ para refazer a tarefa).")
        if self.agent is not None:
            try:
                self._saved_messages = self.agent.provider.export_messages()
            except Exception:
                pass
        self._refresh_queue()
        self.save_project_state(quiet=True)

    def _after_cleanup(self):
        if self.queue_running:
            QTimer.singleShot(300, self._next_in_queue)

    def _selected_task(self) -> QueueTask | None:
        row = self.queue_list.currentRow()
        return self.queue[row] if 0 <= row < len(self.queue) else None

    def _move_task(self, delta: int):
        row = self.queue_list.currentRow()
        new = row + delta
        if 0 <= row < len(self.queue) and 0 <= new < len(self.queue):
            self.queue[row], self.queue[new] = self.queue[new], self.queue[row]
            self._refresh_queue()
            self.queue_list.setCurrentRow(new)
            self.save_project_state(quiet=True)

    def _retry_task(self):
        task = self._selected_task()
        if task and task.status != "executando":
            task.status, task.note = "pendente", ""
            self._refresh_queue()
            self.save_project_state(quiet=True)

    def _remove_task(self):
        task = self._selected_task()
        if task and task.status != "executando":
            self.queue.remove(task)
            self._refresh_queue()
            self.save_project_state(quiet=True)

    def _clear_done(self):
        self.queue = [t for t in self.queue if t.status != "concluida"]
        self._refresh_queue()
        self.save_project_state(quiet=True)

    def _refresh_queue(self):
        if not hasattr(self, "queue_list"):
            return
        row = self.queue_list.currentRow()
        self.queue_list.clear()
        for i, t in enumerate(self.queue, 1):
            icon, color = QUEUE_ICONS.get(t.status, QUEUE_ICONS["pendente"])
            text = f"{icon}  {i}. {t.text[:160]}"
            if t.note:
                text += f"\n      {t.note}"
            item = QListWidgetItem(text)
            item.setForeground(QColor(color if t.status != "pendente" else theme.TEXT))
            item.setToolTip(t.text)
            self.queue_list.addItem(item)
        if not self.queue:
            self.queue_list.addItem("Fila vazia. Escreva uma tarefa e clique em + Adicionar à fila, "
                                    "ou mande pendências para cá.")
        self.queue_list.setCurrentRow(min(row, len(self.queue) - 1))
        pending = sum(t.status == "pendente" for t in self.queue)
        self.queue_run_btn.setText(f"▶ Processar fila ({pending})" if not self.queue_running else "▶ Processando…")
        self.queue_run_btn.setEnabled(not self.queue_running and pending > 0)
        self.queue_pause_btn.setEnabled(self.queue_running)

    # ------------------------------------------------------------ estado salvo

    def _collect_state(self) -> ProjectState:
        return ProjectState(
            provider=self.settings.provider,
            model={"local": self.settings.local_model, "cloud": self.settings.cloud_model}.get(
                self.settings.provider, self.settings.anthropic_model),
            messages=self._resume_messages if self._resume_messages is not None else self._saved_messages,
            chat_html=self.chat.toHtml() if self.chat.toPlainText().strip() else "",
            plan=self._plan_steps,
            queue=self.queue,
            activity=[list(a) for a in self.activity[:30]],
        )

    def save_project_state(self, quiet: bool = False) -> bool:
        if not self.project or self._state_loaded_for != self.project:
            return False
        try:
            save_state(self.project, self._collect_state())
        except OSError as e:
            if not quiet:
                QMessageBox.warning(self, "Salvar estado", f"Não consegui salvar: {e}")
            return False
        self._refresh_state_label()
        if not quiet:
            self.add_activity("ok", "Estado do projeto salvo")
            self._system("Estado salvo. Ao reabrir o projeto, tudo volta como está agora.")
        return True

    def _load_project_state(self, path: Path):
        """Chamado ao abrir o projeto: traz de volta conversa, plano, fila e atividades."""
        self.queue = []
        self._plan_steps = []
        self._saved_messages = []
        self._resume_messages = None
        self._resume_context = None
        self._current_task = None
        self.queue_running = False
        self.chat.clear()
        self.plan_box.hide()
        self._state_loaded_for = path
        state = load_state(path)
        if state is None:
            self._refresh_queue()
            self._refresh_state_label()
            return
        self.queue = state.queue
        if state.chat_html:
            self.chat.setHtml(state.chat_html)
        if state.plan:
            self._plan(state.plan)
        if state.activity:
            self.activity = [tuple(a) for a in state.activity] + [
                a for a in self.activity if a not in state.activity][:30]
            self._refresh_activity()
        if state.messages:
            if state.provider == self.settings.provider:
                self._resume_messages = state.messages
            else:  # outra IA: o formato da conversa não é o mesmo; vai um resumo
                self._resume_context = resume_prompt(state)
        self._refresh_queue()
        self._refresh_state_label(state)
        self._system(f"Projeto retomado do estado salvo ({state.summary()}). "
                     "Clique em ▶ Retomar projeto para a IA continuar de onde parou.")
        self.add_activity("ok", "Estado anterior do projeto carregado")

    def _refresh_state_label(self, state: ProjectState | None = None):
        if not hasattr(self, "state_lbl"):
            return
        if state is None and self.project:
            state = load_state(self.project)
        text = f"Último estado: {state.summary()}" if state else "Nenhum estado salvo ainda."
        self.state_lbl.setText(text)
        if state:
            same_day = time.strftime("%d%m%Y", time.localtime(state.saved_at)) == time.strftime("%d%m%Y")
            when = time.strftime("%H:%M" if same_day else "%d/%m", time.localtime(state.saved_at))
            self.side_state_lbl.setText(f"salvo {when}")
            self.side_state_lbl.setToolTip(state.summary())
        else:
            self.side_state_lbl.setText("não salvo")

    def resume_project(self):
        if self.thread is not None:
            return
        if not self.project:
            QMessageBox.information(self, "Retomar", "Abra um projeto primeiro.")
            return
        if any(t.status == "pendente" for t in self.queue):
            self._system("Retomando: processando a fila de tarefas pendentes.")
            self.process_queue()
        elif self._resume_messages or self._resume_context or self._saved_messages:
            self.submit(RESUME_PROMPT)
        else:
            QMessageBox.information(self, "Retomar", "Não há trabalho salvo para retomar neste projeto.\n"
                                                     "Converse com a IA ou monte uma fila de tarefas.")

    def _apply_resume(self, agent, text: str) -> str:
        """Na primeira mensagem depois de abrir o projeto, devolve a conversa salva ao agente."""
        if self._resume_messages:
            try:
                agent.provider.import_messages(self._resume_messages)
            except Exception:
                pass
            self._saved_messages = self._resume_messages
        elif self._resume_context:
            text = f"{self._resume_context}\n\nPedido atual:\n{text}"
        self._resume_messages = None
        self._resume_context = None
        return text

    # ================================================================ Pendências

    def _page_pending(self) -> QWidget:
        page, lay = self._page_shell("Pendências", "Tudo o que falta para o projeto ficar completo: arquivos "
                                                   "ausentes, TODOs, verificações que falharam e itens da Conclusão.")
        row = QHBoxLayout()
        row.addWidget(_button("⟳ Atualizar lista", self.refresh_pending, "primary"))
        row.addWidget(_button("✦ Resolver com o agente", self._resolve_pending, "outline",
                              "Manda a pendência selecionada para a IA resolver agora."))
        row.addWidget(_button("+ Selecionadas para a fila", lambda: self._queue_pending(False)))
        row.addWidget(_button("+ Todas para a fila", lambda: self._queue_pending(True)))
        row.addStretch()
        lay.addLayout(row)
        self.pending_summary = QLabel("Abra um projeto e clique em Atualizar lista.")
        lay.addWidget(self.pending_summary)
        self.pending_table = _table(["Tipo", "Pendência", "Onde"], 1)
        self.pending_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.pending_table.itemDoubleClicked.connect(self._open_pending)
        lay.addWidget(self.pending_table, 1)
        return page

    def refresh_pending(self):
        if not self.project:
            return
        root = self.project
        self.pending_summary.setText("Procurando pendências…")

        def done(found):
            if self.project != root:
                return
            items = list(found)
            for name, status, detail in self._conclusion_items():
                if status in ("ATENÇÃO", "PENDENTE", "FAIL"):
                    items.append(pending_mod.Pending(
                        "Conclusão", f"{name}: {status.lower()} — {detail}", "", 0,
                        f"O item '{name}' da conclusão do projeto está {status} ({detail}). "
                        "Investigue e resolva para que ele passe."))
            for res in self.gate_results.values():
                if res.status == "FAIL":
                    tail = "\n".join(res.output.strip().splitlines()[-30:])
                    items.append(pending_mod.Pending(
                        "Verificação", f"{res.name} falhou", "", 0,
                        f"A verificação '{res.name}' ({res.command or ''}) falhou. Saída:\n{tail}\n"
                        "Corrija a causa e rode a verificação de novo para confirmar."))
            for p in self.problems[:50]:
                items.append(pending_mod.Pending("Problema", p.message[:160], p.path, p.line,
                                                 f"Corrija este problema em {p.path}, linha {p.line}: {p.message}"))
            self.pending_items = items
            self._show_pending()

        self.bg.start(lambda: pending_mod.scan_files(root), on_done=done,
                      on_error=lambda m: self.pending_summary.setText(f"Falhou: {m}"))

    def _show_pending(self):
        t = self.pending_table
        t.setRowCount(0)
        colors = {"Arquivo ausente": theme.RED, "Verificação": theme.RED, "Problema": theme.YELLOW,
                  "Conclusão": theme.YELLOW, "TODO": theme.ACCENT}
        for p in self.pending_items:
            r = t.rowCount()
            t.insertRow(r)
            t.setItem(r, 0, _item(p.kind, colors.get(p.kind), p))
            t.setItem(r, 1, _item(p.title))
            t.setItem(r, 2, _item(f"{p.path}:{p.line}" if p.path else ""))
        t.resizeColumnToContents(0)
        n = len(self.pending_items)
        self.pending_summary.setText(f"{n} pendência(s). Duplo clique abre o arquivo." if n
                                     else "Nenhuma pendência encontrada. 🎉")
        self.nav_buttons["pendencias"].setText(f"☑   Pendências ({n})" if n else "☑   Pendências")

    def _selected_pending(self) -> list[pending_mod.Pending]:
        rows = sorted({i.row() for i in self.pending_table.selectedIndexes()})
        return [self.pending_table.item(r, 0).data(Qt.UserRole) for r in rows]

    def _resolve_pending(self):
        sel = self._selected_pending()
        if not sel:
            QMessageBox.information(self, "Pendências", "Selecione uma pendência na lista.")
            return
        self.submit("\n\n".join(p.fix_prompt for p in sel))

    def _queue_pending(self, all_items: bool):
        items = self.pending_items if all_items else self._selected_pending()
        if items:
            self.add_to_queue([p.fix_prompt for p in items])
            self.go("agente")

    def _open_pending(self, item):
        p = self.pending_table.item(item.row(), 0).data(Qt.UserRole)
        if p and p.path and self.project:
            self.open_in_editor(self.project / p.path, p.line)

    # ============================================================ Atualizar Build

    def _page_update(self) -> QWidget:
        page, lay = self._page_shell("Atualizar Build", "Versões das ferramentas do projeto, vulnerabilidades "
                                                        "conhecidas e “peças” prontas em repositórios do mundo todo.")
        row = QHBoxLayout()
        row.addWidget(_button("⟳ Verificar atualizações", self.check_updates, "primary"))
        row.addWidget(_button("✦ Atualizar dependências com o agente", self._agent_update_deps, "outline"))
        row.addWidget(_button("💡 Análise de melhorias com IA", self._agent_improvements, None,
                              "A IA avalia ferramentas, build e o que modernizar, sem alterar arquivos."))
        row.addWidget(_button("⇩ Baixar app (ZIP)", self.download_app))
        row.addStretch()
        lay.addLayout(row)
        split = QSplitter(Qt.Vertical)
        card = Card("DEPENDÊNCIAS", "📦")
        self.deps_status = QLabel("Clique em Verificar atualizações (consulta PyPI, npm e OSV.dev).")
        self.deps_status.setWordWrap(True)
        card.body.addWidget(self.deps_status)
        self.deps_table = _table(["Pacote", "Origem", "Versão no projeto", "Mais recente", "Licença",
                                  "Vulnerabilidades"], 5)
        self.deps_table.itemDoubleClicked.connect(self._open_dep_vuln)
        card.body.addWidget(self.deps_table, 1)
        split.addWidget(card)

        card = Card("PEÇAS DE REPOSITÓRIOS", "🧩")
        r = QHBoxLayout()
        r.addWidget(QLabel("Perfil:"))
        self.profile_combo = QComboBox()
        self.profile_combo.addItem("Todos os perfis", "")
        for name, why in forges_mod.PROFILES.items():
            self.profile_combo.addItem(name, name)
            self.profile_combo.setItemData(self.profile_combo.count() - 1, why, Qt.ToolTipRole)
        self.profile_combo.currentIndexChanged.connect(self._profile_changed)
        r.addWidget(self.profile_combo)
        self.piece_query = QLineEdit()
        self.piece_query.setPlaceholderText("O que procurar (ex.: login oauth, gráfico, editor markdown)")
        self.piece_query.returnPressed.connect(self.search_pieces)
        r.addWidget(self.piece_query, 1)
        self.selfhost_url = QLineEdit()
        self.selfhost_url.setPlaceholderText("Seu Gitea/Forgejo (opcional): https://git.minhaempresa")
        self.selfhost_url.setFixedWidth(280)
        r.addWidget(self.selfhost_url)
        self.piece_btn = _button("🔍 Buscar", self.search_pieces, "primary")
        r.addWidget(self.piece_btn)
        card.body.addLayout(r)
        self.profile_why = QLabel()
        self.profile_why.setWordWrap(True)
        self.profile_why.setTextFormat(Qt.RichText)
        self.profile_why.setOpenExternalLinks(True)
        card.body.addWidget(self.profile_why)
        self.repo_table = _table(["Forja", "Repositório", "★", "Licença", "Atualizado", "Descrição"], 5)
        self.repo_table.itemDoubleClicked.connect(self._open_repo)
        card.body.addWidget(self.repo_table, 1)
        r = QHBoxLayout()
        r.addWidget(QLabel("<span style='color:#7fa6bb'>Duplo clique abre no navegador.</span>"))
        r.addStretch()
        r.addWidget(_button("✦ Avaliar peça com o agente", self._agent_eval_piece, "outline",
                            "A IA avalia licença, manutenção e como integrar a peça, sem alterar arquivos."))
        r.addWidget(_button("+ Integrar peça (fila)", self._queue_piece, None,
                            "Coloca na fila uma tarefa para integrar a peça ao projeto."))
        card.body.addLayout(r)
        split.addWidget(card)
        lay.addWidget(split, 1)
        self._profile_changed()
        return page

    def _profile_changed(self):
        profile = self.profile_combo.currentData()
        query = self.piece_query.text().strip() or "consulta"
        lines = []
        for name, why in forges_mod.PROFILES.items():
            if profile and name != profile:
                continue
            parts = []
            for f in forges_mod.FORGES:
                if f.profile != name:
                    continue
                link = forges_mod.web_link(f, query)
                tag = "API" if f.search else ("link" if link else "—")
                label = f"<a href='{html.escape(link)}' style='color:{theme.ACCENT}'>{f.name}</a>" if link else f.name
                parts.append(f"{label} <span style='color:#7fa6bb'>({tag})</span>")
            lines.append(f"<b>{name}</b> — <i>{why}</i>: " + ", ".join(parts))
        self.profile_why.setText("<br>".join(lines))

    def check_updates(self):
        if not self.project:
            QMessageBox.information(self, "Atualizar Build", "Abra um projeto primeiro.")
            return
        root = self.project
        self.deps_status.setText("Consultando…")

        def done(result):
            found, vuln_error = result
            self.deps_found = found
            self._show_deps(vuln_error)
            self._show_security()

        self.bg.start(lambda progress: deps_mod.analyze(root, progress), on_done=done,
                      on_progress=self.deps_status.setText,
                      on_error=lambda m: self.deps_status.setText(f"Falhou: {m}"))

    def _show_deps(self, vuln_error: str | None = None):
        t = self.deps_table
        t.setRowCount(0)
        for d in self.deps_found:
            r = t.rowCount()
            t.insertRow(r)
            t.setItem(r, 0, _item(d.name, None, d))
            t.setItem(r, 1, _item(f"{d.ecosystem} ({d.manifest})"))
            t.setItem(r, 2, _item(d.spec))
            latest = d.latest or d.error or "—"
            t.setItem(r, 3, _item(("⬆ " if d.outdated else "") + latest,
                                  theme.YELLOW if d.outdated else (theme.MUTED if d.error else theme.GREEN)))
            t.setItem(r, 4, _item(d.license or "—"))
            vul = ", ".join(v["id"] for v in d.vulns) if d.vulns else "nenhuma conhecida"
            t.setItem(r, 5, _item(vul, theme.RED if d.vulns else theme.GREEN))
        for c in range(5):
            t.resizeColumnToContents(c)
        n = len(self.deps_found)
        old = sum(d.outdated for d in self.deps_found)
        vul = sum(bool(d.vulns) for d in self.deps_found)
        if not n:
            text = "Nenhuma dependência encontrada (lê requirements.txt e package.json)."
        else:
            text = f"{n} dependência(s) • {old} desatualizada(s) • {vul} com vulnerabilidade conhecida."
        if vuln_error:
            text += f"  ⚠ {vuln_error}"
        self.deps_status.setText(text)
        self.add_activity("warn" if old or vul else "ok", f"Dependências: {old} desatualizada(s), {vul} vulnerável(is)")

    def _open_dep_vuln(self, item):
        d = self.deps_table.item(item.row(), 0).data(Qt.UserRole)
        if d and d.vulns:
            QDesktopServices.openUrl(QUrl(d.vulns[0]["link"]))

    def _agent_update_deps(self):
        todo = [d for d in self.deps_found if d.outdated or d.vulns]
        if not self.deps_found:
            QMessageBox.information(self, "Atualizar", "Clique em Verificar atualizações primeiro.")
            return
        if not todo:
            QMessageBox.information(self, "Atualizar", "Todas as dependências verificadas estão em dia.")
            return
        lines = [f"- {d.name} ({d.ecosystem}, {d.manifest}): {d.spec} → {d.latest or '?'}"
                 + (f"; vulnerabilidades: {', '.join(v['id'] for v in d.vulns)}" if d.vulns else "") for d in todo]
        self.submit("Atualize estas dependências do projeto, priorizando as vulneráveis:\n" + "\n".join(lines) +
                    "\nAtualize os manifestos com cuidado com versões que quebram compatibilidade (major), "
                    "instale, rode o build e os testes e corrija o que quebrar. Resuma o que mudou.")

    def _agent_improvements(self):
        stack = self.info.stack if self.info else "desconhecido"
        deps_txt = "\n".join(f"- {d.name}: {d.spec} (mais recente {d.latest or '?'})" for d in self.deps_found[:40])
        self.submit(
            f"Faça uma análise de melhorias do build e das ferramentas deste projeto ({stack}). Avalie: "
            "ferramentas de build e empacotamento, versões de linguagem e bibliotecas, testes automatizados, "
            "lint/formatação, CI, desempenho e segurança. Sugira peças open source maduras (com licença "
            "compatível) que substituiriam código feito à mão. Liste por prioridade, com esforço e risco. "
            "Não altere arquivos." + (f"\n\nDependências atuais:\n{deps_txt}" if deps_txt else ""), read_only=True)

    def search_pieces(self):
        query = self.piece_query.text().strip()
        if not query:
            query = forges_mod.suggest_query(self.info.stack if self.info else "")
            self.piece_query.setText(query)
        profile = self.profile_combo.currentData()
        chosen = [f for f in forges_mod.FORGES if not profile or f.profile == profile]
        selfhost = self.selfhost_url.text().strip() or None
        self._profile_changed()
        self.piece_btn.setEnabled(False)
        self.repo_table.setRowCount(0)

        def work(progress):
            found, errors = [], []
            for f in chosen:
                if f.search is None and not (selfhost and f.name.startswith("Forgejo")):
                    continue
                progress(f"Buscando em {f.name}…")
                try:
                    found += forges_mod.search(f, query, 8, self_hosted_url=selfhost)
                except Exception as e:
                    errors.append(f"{f.name}: {type(e).__name__}")
            return found, errors

        def restore():
            self.piece_btn.setEnabled(True)
            self.piece_btn.setText("🔍 Buscar")

        def done(result):
            restore()
            self.repos_found, errors = result
            self.repos_found.sort(key=lambda r: -(r.stars or 0))
            self._show_repos()
            msg = f"{len(self.repos_found)} peça(s) encontrada(s)."
            if errors:
                msg += "  ⚠ Sem resposta: " + ", ".join(errors)
            self.profile_why.setText(self.profile_why.text() + f"<br><b>{html.escape(msg)}</b>")

        def failed(msg):
            restore()
            self._fail("Buscar peças", msg)

        self.bg.start(work, on_done=done, on_progress=self.piece_btn.setText, on_error=failed)

    def _show_repos(self):
        t = self.repo_table
        t.setRowCount(0)
        for repo in self.repos_found:
            r = t.rowCount()
            t.insertRow(r)
            t.setItem(r, 0, _item(repo.forge, theme.ACCENT, repo))
            t.setItem(r, 1, _item(repo.name))
            t.setItem(r, 2, _item(repo.stars if repo.stars is not None else "—"))
            t.setItem(r, 3, _item(repo.license or "—"))
            t.setItem(r, 4, _item(repo.updated or "—"))
            t.setItem(r, 5, _item(repo.description[:200]))
        for c in range(5):
            t.resizeColumnToContents(c)

    def _selected_repo(self) -> forges_mod.Repo | None:
        row = self.repo_table.currentRow()
        item = self.repo_table.item(row, 0) if row >= 0 else None
        return item.data(Qt.UserRole) if item else None

    def _open_repo(self, item):
        repo = self.repo_table.item(item.row(), 0).data(Qt.UserRole)
        if repo:
            QDesktopServices.openUrl(QUrl(repo.url))

    def _agent_eval_piece(self):
        repo = self._selected_repo()
        if not repo:
            QMessageBox.information(self, "Peças", "Selecione uma peça na lista.")
            return
        self.submit(f"Avalie se vale a pena usar a peça {repo.name} ({repo.url}, {repo.forge}, "
                    f"licença {repo.license or 'não informada'}, {repo.stars or 0} estrelas, atualizada em "
                    f"{repo.updated or '?'}) neste projeto. Descrição: {repo.description}\n"
                    "Considere compatibilidade de licença, manutenção, segurança, tamanho e como ela se "
                    "encaixaria no código atual (quais arquivos mudariam). Não altere arquivos.", read_only=True)

    def _queue_piece(self):
        repo = self._selected_repo()
        if not repo:
            QMessageBox.information(self, "Peças", "Selecione uma peça na lista.")
            return
        self.add_to_queue([f"Integre ao projeto a peça {repo.name} ({repo.url}). Use o gerenciador de pacotes "
                           "quando ela for publicada como pacote; senão, copie só o necessário respeitando a "
                           "licença (registre a origem e a licença). Ajuste o código, rode build e testes."])

    # ========================================================= Análise de Segurança

    def _page_security(self) -> QWidget:
        page, lay = self._page_shell("Análise de Segurança", "Segredos expostos, código arriscado e dependências "
                                                             "com vulnerabilidades conhecidas.")
        row = QHBoxLayout()
        row.addWidget(_button("▶ Analisar agora", self.run_security, "primary"))
        row.addWidget(_button("✦ Revisão de segurança pelo agente", self._agent_security_review, "outline",
                              "A IA revisa o código procurando falhas, sem alterar arquivos."))
        row.addWidget(_button("✦ Corrigir selecionados", self._agent_fix_findings))
        row.addStretch()
        lay.addLayout(row)
        self.sec_summary = QLabel("Clique em Analisar agora.")
        self.sec_summary.setTextFormat(Qt.RichText)
        lay.addWidget(self.sec_summary)
        self.sec_table = _table(["Severidade", "Categoria", "Onde", "O que significa"], 3)
        self.sec_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.sec_table.itemDoubleClicked.connect(self._open_finding)
        lay.addWidget(self.sec_table, 1)
        return page

    def run_security(self):
        if not self.project:
            QMessageBox.information(self, "Segurança", "Abra um projeto primeiro.")
            return
        root = self.project
        self.sec_summary.setText("Analisando código…")

        def done(result):
            self.security_findings = result
            self._show_security()
            self.sec_summary.setText(self.sec_summary.text() + "  • Consultando vulnerabilidades de dependências…")
            self.bg.start(lambda: deps_mod.analyze(root), on_done=lambda r: (
                setattr(self, "deps_found", r[0]), self._show_deps(r[1]), self._show_security()),
                on_error=lambda m: self._show_security())

        self.bg.start(lambda: security_mod.full_scan(root), on_done=done,
                      on_error=lambda m: self.sec_summary.setText(f"Falhou: {m}"))

    def _all_findings(self) -> list[security_mod.Finding]:
        out = list(self.security_findings)
        for d in self.deps_found:
            for v in d.vulns:
                out.append(security_mod.Finding("ALTA", "Dependência vulnerável", d.manifest, 0,
                                                f"{d.name} {d.spec}: {v['id']} — {v['link']}"))
        order = {"ALTA": 0, "MÉDIA": 1, "BAIXA": 2}
        return sorted(out, key=lambda f: order.get(f.severity, 3))

    def _show_security(self):
        if not hasattr(self, "sec_table"):
            return
        findings = self._all_findings()
        t = self.sec_table
        t.setRowCount(0)
        for f in findings:
            r = t.rowCount()
            t.insertRow(r)
            t.setItem(r, 0, _item(f.severity, SEVERITY_COLORS.get(f.severity), f))
            t.setItem(r, 1, _item(f.category))
            t.setItem(r, 2, _item(f"{f.path}:{f.line}" if f.line else f.path))
            t.setItem(r, 3, _item(f.message))
        for c in range(3):
            t.resizeColumnToContents(c)
        counts = {s: sum(f.severity == s for f in findings) for s in ("ALTA", "MÉDIA", "BAIXA")}
        if not findings:
            self.sec_summary.setText(f"<span style='color:{theme.GREEN}'>✔ Nada encontrado.</span> "
                                     "A análise automática não substitui uma revisão humana.")
        else:
            self.sec_summary.setText(" • ".join(
                f"<span style='color:{SEVERITY_COLORS[s]}'>{n} {s.lower()}</span>" for s, n in counts.items())
                + " — duplo clique abre o arquivo.")

    def _selected_findings(self) -> list[security_mod.Finding]:
        rows = sorted({i.row() for i in self.sec_table.selectedIndexes()})
        return [self.sec_table.item(r, 0).data(Qt.UserRole) for r in rows]

    def _open_finding(self, item):
        f = self.sec_table.item(item.row(), 0).data(Qt.UserRole)
        if f and f.line and self.project:
            self.open_in_editor(self.project / f.path, f.line)

    def _agent_security_review(self):
        known = "\n".join(f"- [{f.severity}] {f.category} em {f.path}:{f.line}: {f.message}"
                          for f in self._all_findings()[:30])
        self.submit("Faça uma revisão de segurança deste projeto: injeções (SQL, comando, XSS), autenticação e "
                    "sessões, segredos, validação de entrada, dependências, permissões de arquivos e rede. "
                    "Para cada problema diga gravidade, onde está e como corrigir. Não altere arquivos."
                    + (f"\n\nAchados da análise automática:\n{known}" if known else ""), read_only=True)

    def _agent_fix_findings(self):
        sel = self._selected_findings()
        if not sel:
            QMessageBox.information(self, "Segurança", "Selecione um ou mais achados na lista.")
            return
        lines = "\n".join(f"- [{f.severity}] {f.category} em {f.path}:{f.line}: {f.message}" for f in sel)
        self.submit(f"Corrija estes problemas de segurança, sem quebrar o funcionamento:\n{lines}\n"
                    "Explique cada correção e rode os testes se houver.")

    # ================================================================ Baixar app

    def download_app(self):
        if not self.project:
            QMessageBox.information(self, "Baixar app", "Abra um projeto primeiro.")
            return
        out = build_output(self.project)
        if out is None:
            ask = QMessageBox.question(
                self, "Baixar app",
                "Ainda não há app construído neste projeto (pastas dist/, build/, out/, release/...).\n\n"
                "Quer baixar o código-fonte do projeto em ZIP?\n"
                "(Para construir o app, peça ao agente: “gere o build de produção”.)")
            if ask == QMessageBox.Yes:
                self.export_project()
            return
        default = str(Path.home() / f"{self.project.name}-app-{time.strftime('%Y%m%d-%H%M')}.zip")
        dest, _ = QFileDialog.getSaveFileName(self, "Baixar app construído", default, "Arquivos ZIP (*.zip)")
        if not dest:
            return
        name = self.project.name
        self.bg.start(lambda: zip_folder(out, Path(dest), name), on_done=self._app_zipped,
                      on_error=lambda m: self._fail("Baixar app", m))

    def _app_zipped(self, result):
        path, count = result
        self.build_view.appendPlainText(f"App construído compactado: {path} ({count} arquivos)")
        self.log(f"[BUILD] App em ZIP: {path}")
        self.add_activity("ok", f"App baixado em ZIP ({count} arquivos)")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
