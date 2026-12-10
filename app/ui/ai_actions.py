"""Chamadas de IA em segundo plano, chat e confirmação de API externa.

Mixin de ``MainWindow``: usa os atributos criados em ``MainWindow.__init__``.
"""
from pathlib import Path

from app.core.local_shell import run_shell
from PySide6.QtWidgets import (
    QMessageBox,
)

from app.core.background import BackgroundTask
from app.agent.memory import add_note, load_memory
from app.agent.project_init import TARGET as INIT_TARGET, clean_markdown, init_prompt
from app.agent.proposal import ChangeProposal, FileChange
import difflib
import requests

CHAT_LANGUAGE = "Responda em português do Brasil, de forma objetiva.\n\n"

CHAT_HELP = """Comandos do chat:
  !comando            roda um comando no projeto (ex.: !pytest -q)
  /enviar [pergunta]  manda o resultado do último !comando à IA (segredos mascarados)
  /init               a IA escreve o AGENTS.md do projeto (revise no DIFF)
  /lembrar <fato>     anota um fato na memória do projeto (o agente lê em toda sessão)
  /memoria            mostra a memória do projeto
  /ajuda              esta lista"""



class AIActionsMixin:
    def _refresh_ai_health(self):
        """Verifica a IA numa thread de fundo; nunca bloqueia a interface."""
        if self._health_task is not None and self._health_task.is_running():
            return
        task = BackgroundTask(self.ai.health, self)
        task.succeeded.connect(self._set_ai_online)
        task.failed.connect(lambda _e: self._set_ai_online(False))
        self._health_task = task.start()

    def _set_ai_online(self, online):
        profile = self.profile_manager.get_active()
        mode = "LOCAL" if not profile.requires_key else "API"
        self.ai_state.setText(f"● IA {mode} ATIVA" if online else f"● IA {mode} OFFLINE")
        self.ai_state.setStyleSheet("color:#12efaa;font-weight:700;" if online else "color:#ffca4a;font-weight:700;")

    # ----- Execução de IA em segundo plano -----

    def _run_ai(self, label, fn, on_success, show_dialog_on_error=True, on_progress=None,
                ai_task_name="chat"):
        """Roda ``fn`` (chamada bloqueante à IA) fora da thread da interface.

        Com ``on_progress``, ``fn`` recebe a tarefa (``task.report``/``task.cancelled``).
        """
        if self.ai_task is not None:
            QMessageBox.information(self, "IA", "A IA já está trabalhando. Aguarde ou cancele.")
            return None
        self.log(f"[IA] {label}...")
        task = BackgroundTask(fn, self, pass_task=on_progress is not None)
        if on_progress is not None:
            task.progress.connect(on_progress)
        self.ai_task = task
        self._set_ai_busy(label)

        def done(result):
            if self._finish_ai_task(task):
                on_success(result)

        def fail(error):
            if self._finish_ai_task(task):
                self._report_ai_error(label, error, show_dialog_on_error, ai_task_name)

        task.succeeded.connect(done)
        task.failed.connect(fail)
        return task.start()

    def _finish_ai_task(self, task) -> bool:
        if self.ai_task is not task:
            return False
        self.ai_task = None
        self._set_ai_busy(None)
        return True

    def _set_ai_busy(self, label):
        busy = label is not None
        for w in self.ai_action_widgets:
            w.setEnabled(not busy)
        self.ai_busy_lbl.setText(f"⏳ IA trabalhando: {label}" if busy else "")
        self.cancel_ai_btn.setVisible(busy)

    def cancel_ai_task(self):
        task = self.ai_task
        if task is None:
            return
        task.cancel()
        self._finish_ai_task(task)
        self.log("[IA] Cancelado. A geração no servidor foi interrompida.")
        self.chat.appendPlainText("IA: operação cancelada.")

    def _report_ai_error(self, label, error, show_dialog, ai_task_name="chat"):
        if isinstance(error, requests.ConnectionError):
            profile, _model = self.ai_router.resolved_target(ai_task_name)
            text = (f"Não foi possível conectar à IA em {profile.base_url}. "
                    "Verifique se o servidor está rodando (botão IA / APIs).")
        elif isinstance(error, requests.Timeout):
            text = "A IA demorou demais para responder (timeout do perfil)."
        else:
            text = str(error)
        self.log(f"[IA:ERRO] {label}: {text}")
        self.chat.appendPlainText(f"IA: erro em '{label}': {text}")
        if show_dialog:
            QMessageBox.critical(self, f"Falha: {label}", text)

    def _external_confirm_callback(self, request):
        answer = QMessageBox.question(
            self,
            "Confirmar chamada externa",
            f"Esta operação usará API externa.\n\n"
            f"Perfil: {request.profile_name}\n"
            f"Modelo: {request.model}\n"
            f"Tarefa: {request.task}\n\n"
            "Deseja continuar?"
        )
        return answer == QMessageBox.Yes

    # ----- Respostas aos pedaços (streaming) no painel de chat -----

    def _stream_ai(self, label, header, call, ai_task_name="chat", show_dialog_on_error=False,
                   on_done=None):
        """Roda ``call(on_token)`` em segundo plano mostrando a resposta no chat aos pedaços.
        Cancelar interrompe a geração no servidor."""
        def work(task):
            def on_token(piece):
                task.report(piece)
                return not task.cancelled
            return call(on_token)

        started = []

        def on_piece(piece):
            if not started:
                self.chat.appendPlainText(header)
                started.append(True)
            cursor = self.chat.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            cursor.insertText(piece)
            self.chat.setTextCursor(cursor)
            self.chat.ensureCursorVisible()

        def done(answer):
            if not started:  # servidor respondeu sem pedaços
                self.chat.appendPlainText(header + answer.strip())
            if on_done:
                on_done(answer)

        self._run_ai(label, work, done, show_dialog_on_error=show_dialog_on_error,
                     on_progress=on_piece, ai_task_name=ai_task_name)

    def analyze_project(self):
        if not self.current_project:
            QMessageBox.information(self, "Analisar projeto", "Abra ou importe um projeto primeiro.")
            return
        project = self.current_project

        def finished(_answer):
            if self.agent.last_context_note:
                self.log(f"[IA:AVISO] {self.agent.last_context_note}")
            self.log("[OK] Análise concluída.")

        self._stream_ai(
            "Análise do projeto", "IA:\n",
            lambda on_token: self.agent.analyze(project, on_token=on_token),
            ai_task_name="analysis", show_dialog_on_error=True, on_done=finished,
        )

    def explain_code(self):
        current_editor = self.editor_tabs.current_editor()
        state = current_editor.state if current_editor else None
        if state is None or not self.current_project:
            self.chat.appendPlainText("IA: abra um arquivo no Editor primeiro.")
            return
        rel = state.path.relative_to(self.current_project).as_posix()
        selected = current_editor.editor.textCursor().selectedText().strip()
        focus = selected if selected else state.current_text[:12000]
        prompt = (
            f"Explique o código abaixo do arquivo {rel} em português, de forma objetiva. "
            "Destaque função, fluxo, riscos e pontos de melhoria. Não proponha alteração automática.\n\n"
            + focus
        )
        self._stream_ai(
            f"Explicação de {rel}", "IA:\n",
            lambda on_token: self.external_ai.chat(prompt, task="code", on_token=on_token),
            ai_task_name="code",
        )

    def send_prompt(self):
        text = self.prompt.text().strip()
        if not text:
            return
        if text.startswith("!"):
            return self._run_user_command(text[1:].strip())
        if text == "/enviar" or text.startswith("/enviar "):
            return self._send_shell_result(text[len("/enviar"):].strip())
        command, _, rest = text.partition(" ")
        if command in ("/init", "/lembrar", "/memoria", "/memória", "/ajuda", "/help"):
            self.prompt.clear()
            return self._chat_command(command, rest.strip())
        if self.prompt_mode.currentText() == "Agente":
            if self.current_project:
                return self.run_agent(green=False, goal=text)
            self.chat.appendPlainText("(Sem projeto aberto: mensagem enviada ao chat. "
                                      "Abra um projeto para o agente trabalhar nos arquivos.)")
        self.chat.appendPlainText(f"Você: {text}")
        self.prompt.clear()
        question = CHAT_LANGUAGE + text
        self._stream_ai(
            "Chat", "IA: ",
            lambda on_token: self.external_ai.chat(question, task="chat", on_token=on_token),
        )

    # ----- comandos /… do chat (ideias do Claude Code / Codex) -----

    def _chat_command(self, command, arg):
        if command in ("/ajuda", "/help"):
            self.chat.appendPlainText(CHAT_HELP)
            return
        if not self.current_project:
            self.chat.appendPlainText("Abra um projeto primeiro.")
            return
        if command == "/init":
            return self.init_agents_md()
        if command == "/lembrar":
            if not arg:
                self.chat.appendPlainText("Use: /lembrar <fato sobre o projeto>")
                return
            note = add_note(self.current_project, arg)
            self.chat.appendPlainText(f"🧠 Anotado na memória do projeto: {note}")
            return
        memory = load_memory(self.current_project)
        self.chat.appendPlainText("🧠 Memória do projeto:\n" + (memory or "(vazia — use /lembrar <fato>)"))

    def init_agents_md(self):
        project = self.current_project
        prompt = init_prompt(project, getattr(self, "current_stack", ""))
        self.chat.appendPlainText(f"Você: /init — gerar {INIT_TARGET} a partir do projeto")

        def finished(answer):
            if project != self.current_project:
                return
            content = clean_markdown(answer)
            if not content.strip():
                self.chat.appendPlainText("IA: resposta vazia; nada a propor.")
                return
            target = project / INIT_TARGET
            old = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
            if old == content:
                self.chat.appendPlainText(f"{INIT_TARGET} já está igual ao proposto.")
                return
            self.pending_proposal = ChangeProposal(
                summary=f"/init: {INIT_TARGET}", changes=[FileChange(INIT_TARGET, content, "/init")])
            self.diff_view.setPlainText("".join(difflib.unified_diff(
                old.splitlines(True), content.splitlines(True),
                fromfile=f"a/{INIT_TARGET}", tofile=f"b/{INIT_TARGET}")))
            self.center_tabs.setCurrentWidget(self.diff_view)
            self.chat.appendPlainText(
                f"\n{INIT_TARGET} proposto. Revise a aba DIFF e use Aplicar DIFF ou Rejeitar DIFF. "
                "Depois de aplicado, o agente segue essas instruções em toda sessão.")

        self._stream_ai(f"/init {INIT_TARGET}", "IA:\n",
                        lambda on_token: self.external_ai.chat(prompt, task="analysis", on_token=on_token),
                        ai_task_name="analysis", show_dialog_on_error=True, on_done=finished)

    def _editor_ask_ai(self, state, text):
        if not self.current_project:
            return
        rel = state.path.relative_to(self.current_project).as_posix()
        request = self.prompt.text().strip() or (
            "Revise e melhore com cuidado. Preserve o comportamento existente e "
            "corrija apenas problemas claros."
        )
        self.run_agent(green=False, goal=f"Trabalhe no arquivo {rel}: {request}")

    # ----- "!comando" no chat (ideia do Aether Agent) -----

    def _run_user_command(self, command):
        if not command:
            return
        cwd = str(self.current_project or Path.home())
        self.prompt.clear()
        self.chat.appendPlainText(f"$ {command}")

        def done(result):
            self.last_shell_result = result
            status = "cancelado" if result.cancelled else f"código {result.returncode}"
            self.chat.appendPlainText(
                (result.output.rstrip()[-4000:] or "(sem saída)")
                + f"\n[{status} • {result.duration_s}s] — digite /enviar (ou /enviar <pergunta>) "
                "para mandar este resultado à IA.")
            self.log(f"[TERMINAL] {command} → {status}")
            if self.current_project and not result.cancelled:
                self._mark_verification_stale("comando no terminal")

        self._run_ai(f"Comando: {command[:40]}",
                     lambda task: run_shell(command, cwd, should_stop=lambda: task.cancelled),
                     done, show_dialog_on_error=False, on_progress=lambda _e: None)

    def _send_shell_result(self, question):
        result = getattr(self, "last_shell_result", None)
        self.prompt.clear()
        if result is None:
            self.chat.appendPlainText("Nenhum comando executado ainda. Use !comando primeiro.")
            return
        prompt = CHAT_LANGUAGE + result.for_ai(question)
        self.chat.appendPlainText(f"Você: (enviando resultado de `{result.command}` à IA, segredos mascarados)")
        self._stream_ai("Chat", "IA: ",
                        lambda on_token: self.external_ai.chat(prompt, task="chat", on_token=on_token))

