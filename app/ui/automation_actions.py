"""Automação da IA na janela: objetivo com ciclo completo, níveis de autonomia,
pedidos no chat, eventos (abrir projeto, salvar arquivo) e fila de tarefas.

Mixin de ``MainWindow``; usa os atributos criados em ``MainWindow.__init__``.
"""
from __future__ import annotations

from pathlib import Path
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QMessageBox, QPlainTextEdit,
    QRadioButton, QSpinBox, QVBoxLayout,
)

from app.agent.overlay import Overlay
from app.agent.project_init import TARGET as INIT_TARGET, clean_markdown, init_prompt
from app.agent.proposal import ChangeProposal, FileChange
from app.agent.session import AGENT_SCHEMA, AgentSession, gates_on_overlay
from app.agent.sessions_log import save_session
from app.ai.errors import friendly_ai_error
from app.automation.intents import detect_intent
from app.automation.report import QueueEntry, write_report
from app.automation.settings import LEVELS, AutomationSettings, AutomationStore

GREEN_GOAL = "Faça todos os testes passarem sem remover nem enfraquecer testes."


class AutomationOptionsDialog(QDialog):
    """Opções da automação. Com ``start_label`` vira a janela "antes de iniciar"."""

    def __init__(self, settings: AutomationSettings, parent=None, start_label=None, goal="",
                 queue=False):
        super().__init__(parent)
        self.setWindowTitle("Opções da automação" if start_label else "Automação IA")
        self.settings = AutomationSettings(**vars(settings))
        layout = QVBoxLayout(self)
        if goal:
            title = QLabel(f"<b>Objetivo:</b> {goal}")
            title.setWordWrap(True)
            layout.addWidget(title)
        layout.addWidget(QLabel("<b>Nível de autonomia</b>"))
        self.level_buttons = {}
        for key, text in LEVELS.items():
            radio = QRadioButton(text)
            radio.setChecked(self.settings.level == key)
            self.level_buttons[key] = radio
            layout.addWidget(radio)
        if queue:
            note = QLabel("A fila sempre aplica cada tarefa com backup (Rollback/Histórico desfazem).")
            note.setWordWrap(True)
            layout.addWidget(note)
            for radio in self.level_buttons.values():
                radio.setEnabled(False)
        form = QFormLayout()
        self.green = QCheckBox("Corrigir até os testes passarem (quando o projeto tiver testes)")
        self.green.setChecked(self.settings.green_mode)
        self.max_steps = QSpinBox()
        self.max_steps.setRange(5, 60)
        self.max_steps.setValue(self.settings.max_steps)
        form.addRow(self.green)
        form.addRow("Máximo de passos do agente", self.max_steps)
        layout.addLayout(form)
        layout.addWidget(QLabel("<b>Automações por evento</b>"))
        self.events = {}
        for key, text in [
            ("on_open_analyze", "Ao abrir um projeto: analisar automaticamente"),
            ("on_open_init", "Ao abrir um projeto sem AGENTS.md: gerar um"),
            ("on_save_tests", "Ao salvar um arquivo: rodar os testes em segundo plano"),
            ("on_save_autofix", "Se os testes quebrarem depois de salvar: corrigir sozinho"),
            ("chat_intents", "Entender pedidos no chat (\"roda os testes\", \"desfaz\", \"adicione…\")"),
        ]:
            box = QCheckBox(text)
            box.setChecked(getattr(self.settings, key))
            self.events[key] = box
            layout.addWidget(box)
        self.ask = QCheckBox("Mostrar estas opções antes de iniciar")
        self.ask.setChecked(self.settings.ask_before_start)
        layout.addWidget(self.ask)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self.ok_button = buttons.addButton(start_label or "Salvar", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def result_settings(self) -> AutomationSettings:
        s = self.settings
        s.level = next((k for k, r in self.level_buttons.items() if r.isChecked()), s.level)
        s.green_mode = self.green.isChecked()
        s.max_steps = self.max_steps.value()
        for key, box in self.events.items():
            setattr(s, key, box.isChecked())
        s.ask_before_start = self.ask.isChecked()
        return s


class AutomationActions:
    # ----- configuração -----

    def _init_automation(self):
        self.automation_store = AutomationStore(self.home / "config" / "automation.json")
        self.automation = self.automation_store.load()
        self._automation_project = None     # último projeto em que os eventos de abertura rodaram
        self._gates_origin = None           # "save" | "auto_apply" | None (execução manual)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._tests_after_save)
        self._queue = None

    def open_automation_settings(self):
        dlg = AutomationOptionsDialog(self.automation, self)
        if dlg.exec() == QDialog.Accepted:
            self.automation = dlg.result_settings()
            self.automation_store.save(self.automation)
            self.log(f"[AUTOMAÇÃO] Opções salvas (nível: {self.automation.level}).")

    def _options_before_start(self, goal="", start_label="Iniciar", queue=False):
        """Janela de opções antes de iniciar (pode ser desligada nela mesma)."""
        if not self.automation.ask_before_start:
            return self.automation
        dlg = AutomationOptionsDialog(self.automation, self, start_label=start_label, goal=goal, queue=queue)
        if dlg.exec() != QDialog.Accepted:
            return None
        self.automation = dlg.result_settings()
        self.automation_store.save(self.automation)
        return self.automation

    # ----- objetivo com ciclo completo -----

    def run_objective(self, goal, green=None, ask=True, on_finished=None, force_automatic=False):
        """A IA conduz o ciclo inteiro (ler, editar, testar, corrigir) e, no nível
        Automático, aplica o resultado com backup e roda os testes."""
        if not self.current_project:
            QMessageBox.information(self, "Agente", "Abra ou importe um projeto primeiro.")
            return None
        goal = (goal or "").strip() or GREEN_GOAL
        settings = self._options_before_start(goal) if ask else self.automation
        if settings is None:
            return None
        green_mode = settings.green_mode if green is None else green
        automatic = force_automatic or settings.automatic
        project, stack = self.current_project, self.current_stack
        policy = self.task_policy_manager.get("code")
        external_ok = []
        self.agent_log.setPlainText(
            f"OBJETIVO: {goal}\nNível: {'Automático' if automatic else 'Sugerir'} • "
            f"{'até ficar verde • ' if green_mode else ''}contexto {policy.context_window} tokens\n")
        self.content_tabs.setCurrentWidget(self.agent_log)

        def work(task):
            self._require_ai("code", "O provedor configurado para código não está disponível. "
                                     "Verifique IA / APIs.")

            def chat_fn(prompt):
                # Confirma API externa uma vez por objetivo, não a cada passo.
                if external_ok:
                    return self.ai_router.chat_confirmed_external(prompt, task="code", schema=AGENT_SCHEMA)
                answer = self.external_ai.chat(prompt, task="code", schema=AGENT_SCHEMA)
                external_ok.append(True)
                return answer

            session = AgentSession(
                chat_fn, Overlay(project), gates_fn=gates_on_overlay(stack),
                context_tokens=policy.context_window, max_tokens=policy.max_tokens,
                max_steps=settings.max_steps, green_mode=green_mode,
                on_event=task.report, should_stop=lambda: task.cancelled)
            result = session.run(goal)
            try:
                save_session(project, goal, green_mode, result)
            except OSError:
                pass
            return result

        started = time.monotonic()

        def done(result):
            info = self._objective_finished(project, goal, result, automatic)
            info.seconds = time.monotonic() - started
            if on_finished:
                on_finished(info)

        def failed(error):
            self.agent_log.appendPlainText(f"\n✖ {friendly_ai_error(error)}")
            self.chat.appendPlainText(f"IA: o agente parou: {friendly_ai_error(error)}")
            if on_finished:
                on_finished(QueueEntry(goal, "falhou", friendly_ai_error(error),
                                       seconds=time.monotonic() - started))

        return self._run_ai(f"agente trabalhando: {goal[:60]}", work, done, failed,
                            project=project, on_progress=self._agent_event)

    def _agent_event(self, event):
        kind = event.get("type")
        if kind == "step":
            st = event["step"]
            text = f"\n{'✓' if st.ok else '✖'} Passo {st.number}: {st.action} {st.args_preview()}"
            if st.thought:
                text += f"\n   💭 {st.thought}"
            obs = st.observation if len(st.observation) <= 1500 else st.observation[:1500] + " […]"
            self.agent_log.appendPlainText(text + "\n   " + obs.replace("\n", "\n   "))
        elif kind == "plan":
            done = sum(d for _, d in event["plan"])
            self.log(f"[AGENTE] plano {done}/{len(event['plan'])} etapas")
        elif kind == "memory":
            self.agent_log.appendPlainText(f"\n🧠 Memória do projeto: {event['note']}")
        elif kind == "compacted":
            self.agent_log.appendPlainText(
                f"\nℹ Histórico compactado: passos 1-{event['steps']} resumidos para caber no contexto.")

    def _objective_finished(self, project, goal, res, automatic) -> QueueEntry:
        labels = {"finished": "CONCLUÍDO", "max_steps": "LIMITE DE PASSOS",
                  "cancelled": "CANCELADO", "error": "INTERROMPIDO"}
        gates = {True: "verdes", False: "com falhas", None: "não executados"}[res.gates_green]
        files = [c.path for c in res.changes]
        self.agent_log.appendPlainText(
            f"\n=== {labels.get(res.status, res.status)} — {res.summary}\n"
            f"Testes: {gates} • Arquivos alterados: {len(files)}")
        self.log(f"[AGENTE] {res.status}: {res.summary}")
        entry = QueueEntry(goal, "sem alterações", res.summary, files, gates)
        if res.status == "cancelled":
            entry.status = "cancelado"
            return entry
        if not res.changes:
            self.chat.appendPlainText(f"IA: {res.summary} (nenhuma alteração).")
            return entry
        proposal = ChangeProposal(summary=f"Agente: {res.summary}", changes=res.changes)
        if automatic and not self._has_dirty_editors():
            tx_id = self._apply_automatically(project, proposal)
            if tx_id:
                entry.status = "aplicado"
                self.chat.appendPlainText(
                    f"IA: {res.summary}\nAplicado automaticamente ({len(files)} arquivo(s): "
                    f"{', '.join(files)}). Testes no agente: {gates}. Rollback desfaz.")
                return entry
        if automatic:
            self.chat.appendPlainText("IA: há arquivos com edições não salvas no editor; "
                                      "deixei a mudança como proposta para você revisar.")
        self.pending_proposal = proposal
        self.sync_change_actions()
        self.diff_view.setPlainText(res.diff or "A proposta não gera diferença textual.")
        self.content_tabs.setCurrentWidget(self.diff_view)
        self.chat.appendPlainText(
            f"IA: {res.summary}\nTestes: {gates}. {len(files)} arquivo(s). "
            "Revise a aba DIFF e use Aplicar DIFF ou Rejeitar.")
        entry.status = "proposto"
        return entry

    def _has_dirty_editors(self) -> bool:
        tabs = self.editor_tabs
        for i in range(tabs.count()):
            editor = tabs.widget(i)
            state = getattr(editor, "state", None)
            if state is not None and getattr(state, "dirty", False):
                return True
        return False

    def _apply_automatically(self, project, proposal):
        try:
            tx_id = self.agent.apply(project, proposal)
        except Exception as e:  # noqa: BLE001 - mostrado ao usuário
            self.log(f"[ERRO] Falha ao aplicar automaticamente: {e}")
            QMessageBox.critical(self, "Falha ao aplicar", str(e))
            return None
        self.last_transaction_id = tx_id
        self.pending_proposal = None
        self.sync_change_actions()
        self.diff_view.setPlainText(f"Aplicado automaticamente. Transação {tx_id} (Rollback desfaz).")
        self.log(f"[AUTOMAÇÃO] Alterações aplicadas com backup. Transação: {tx_id}")
        self._reload_open_editors()
        self.invalidate_validation()
        self._load_project_info(self.workspace.inspect_project(project))
        if self.gate_thread is None:
            self._gates_origin = "auto_apply"
            self.run_gates()
        return tx_id

    # ----- pedidos no chat -----

    def handle_chat_intent(self, text) -> bool:
        """True se o texto virou uma ação (e não deve ir para o chat)."""
        if not (self.automation.chat_intents and self.current_project):
            return False
        intent = detect_intent(text)
        actions = {
            "run_tests": self.run_gates,
            "undo": self.rollback_last_transaction,
            "apply": self.apply_pending_proposal,
            "reject": self.reject_pending_proposal,
            "analyze": self.analyze_project,
            "init": self.init_agents_md,
            "fix_tests": lambda: self.run_objective(GREEN_GOAL, green=True),
            "objective": lambda: self.run_objective(text),
        }
        action = actions.get(intent.kind)
        if action is None:
            return False
        self.chat.appendPlainText(f"Você: {text}")
        self.log(f"[AUTOMAÇÃO] Pedido entendido como: {intent.kind}")
        self.prompt.clear()
        action()
        return True

    # ----- /init: AGENTS.md -----

    def init_agents_md(self, quiet=False):
        if not self.current_project:
            return
        project = self.current_project
        automatic = self.automation.automatic

        def work():
            self._require_ai("analysis", "O provedor configurado para análise não está disponível.")
            return clean_markdown(self.external_ai.chat(init_prompt(project, self.current_stack),
                                                        task="analysis"))

        def done(content):
            if not content.strip():
                self.chat.appendPlainText("IA: resposta vazia para o AGENTS.md.")
                return
            target = project / INIT_TARGET
            old = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
            if old == content:
                return
            proposal = ChangeProposal(f"/init: {INIT_TARGET}", [FileChange(INIT_TARGET, content, "/init")])
            if automatic and not self._has_dirty_editors() and self._apply_automatically(project, proposal):
                self.chat.appendPlainText(f"IA: {INIT_TARGET} gerado e aplicado; o agente segue essas "
                                          "instruções em toda tarefa.")
                return
            self.pending_proposal = proposal
            self.sync_change_actions()
            self.diff_view.setPlainText(self.agent.preview_diff(project, proposal))
            self.chat.appendPlainText(f"IA: {INIT_TARGET} proposto. Revise a aba DIFF.")

        self._run_ai(f"escrevendo o {INIT_TARGET}", work, done,
                     lambda e: self.chat.appendPlainText(f"IA: não consegui gerar o {INIT_TARGET}: "
                                                         f"{friendly_ai_error(e)}"),
                     project=project, quiet=quiet)

    # ----- eventos -----

    def automation_project_opened(self):
        """Chamado quando o usuário abre/importa um projeto (não na restauração da sessão)."""
        project = self.current_project
        if project is None or project == self._automation_project:
            return
        self._automation_project = project
        s = self.automation
        wants_init = s.on_open_init and not (Path(project) / INIT_TARGET).exists()
        if not (s.on_open_analyze or wants_init):
            return
        if s.on_open_analyze:
            self.log("[AUTOMAÇÃO] Projeto aberto: análise automática.")
            self._analyze_then(lambda: self.init_agents_md(quiet=True) if wants_init else None)
        else:
            self.init_agents_md(quiet=True)

    def _analyze_then(self, next_step):
        project = self.current_project

        def work():
            self._require_ai("analysis", "O provedor configurado para análise não está disponível.")
            return self.agent.analyze(project)

        def done(answer):
            self.chat.appendPlainText("IA (análise automática):\n" + answer.strip())
            next_step()

        self._run_ai("analisando o projeto aberto", work, done,
                     lambda e: self.log(f"[AUTOMAÇÃO] Análise automática não rodou: {friendly_ai_error(e)}"),
                     project=project, quiet=True)

    def automation_file_saved(self, path):
        if not (self.automation.on_save_tests and self.current_project):
            return
        self._save_timer.start(1500)      # agrupa vários salvamentos seguidos

    def _tests_after_save(self):
        if self.gate_thread is not None or (self._ai_task is not None and self._ai_task.is_running()):
            return
        self.log("[AUTOMAÇÃO] Arquivo salvo: rodando os testes em segundo plano.")
        self._gates_origin = "save"
        self.run_gates()

    def automation_gates_finished(self, results):
        origin, self._gates_origin = self._gates_origin, None
        failed = [r for r in results if r.status in ("FAIL", "ERROR")]
        if origin == "auto_apply":
            self.chat.appendPlainText("IA: testes depois de aplicar: "
                                      + ("✖ com falhas — veja a aba GATES." if failed else "✓ verdes."))
        if origin != "save" or not failed:
            return
        names = ", ".join(r.name for r in failed)
        if self.automation.on_save_autofix:
            self.chat.appendPlainText(f"IA: os testes quebraram depois de salvar ({names}). Corrigindo…")
            self.run_objective(GREEN_GOAL, green=True, ask=False)
        else:
            self.chat.appendPlainText(f"IA: os testes quebraram depois de salvar ({names}). "
                                      "Escreva \"corrija os testes\" para eu consertar.")

    # ----- fila de tarefas -----

    def open_task_queue(self):
        if not self.current_project:
            QMessageBox.information(self, "Fila de tarefas", "Abra ou importe um projeto primeiro.")
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Fila de tarefas")
        layout = QVBoxLayout(dlg)
        layout.addWidget(QLabel("Um objetivo por linha. A IA executa um após o outro e, no fim, "
                                "gera um relatório em .fabrica/relatorios."))
        edit = QPlainTextEdit()
        edit.setPlaceholderText("Adicione validação de e-mail no cadastro\nCrie testes para calc.py\n…")
        layout.addWidget(edit)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Cancel).setText("Cancelar")
        buttons.addButton("Continuar", QDialogButtonBox.AcceptRole)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        if dlg.exec() != QDialog.Accepted:
            return
        self.start_task_queue([line for line in edit.toPlainText().splitlines() if line.strip()])

    def start_task_queue(self, goals):
        goals = [g.strip() for g in goals if g.strip()]
        if not goals or not self.current_project:
            return
        settings = self._options_before_start(f"Fila com {len(goals)} tarefa(s)", "Iniciar fila", queue=True)
        if settings is None:
            return
        self._queue = {"project": self.current_project, "pending": list(goals), "done": []}
        self.chat.appendPlainText(f"IA: fila iniciada com {len(goals)} tarefa(s).")
        self._queue_next()

    def _queue_next(self):
        queue = self._queue
        if queue is None:
            return
        if not queue["pending"] or queue["project"] != self.current_project:
            return self._queue_finish()
        goal = queue["pending"].pop(0)
        queue["current"] = goal
        n = len(queue["done"]) + 1
        self.log(f"[FILA] Tarefa {n}: {goal}")

        def finished(entry):
            if self._queue is not queue:      # fila já encerrada (cancelada)
                return
            queue["current"] = None
            queue["done"].append(entry)
            QTimer.singleShot(0, self._queue_next)

        if self.run_objective(goal, ask=False, on_finished=finished, force_automatic=True) is None:
            queue["done"].append(QueueEntry(goal, "falhou", "não foi possível iniciar"))
            QTimer.singleShot(0, self._queue_next)

    def automation_ai_cancelled(self):
        """Cancelar a IA durante a fila encerra a fila (com relatório)."""
        queue = self._queue
        if queue is None:
            return
        if queue.get("current"):
            queue["done"].append(QueueEntry(queue["current"], "cancelado", "cancelado pelo usuário"))
        self._queue_finish()

    def _queue_finish(self):
        queue, self._queue = self._queue, None
        if not queue or not queue["done"]:
            return
        path = write_report(queue["project"], queue["done"] + [QueueEntry(g, "cancelado") for g in queue["pending"]],
                            "Automático")
        ok = sum(e.status == "aplicado" for e in queue["done"])
        self.chat.appendPlainText(f"IA: fila concluída — {ok} de {len(queue['done'])} tarefa(s) aplicadas. "
                                  f"Relatório: {path}")
        self.log(f"[FILA] Relatório: {path}")
