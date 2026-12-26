"""Agente com ferramentas: iniciar, mostrar passos e receber o resultado.

Mixin de ``MainWindow``: usa os atributos criados em ``MainWindow.__init__``.
"""
from PySide6.QtWidgets import (
    QMessageBox,
)

from app.agent.proposal import ChangeProposal
from app.agent.overlay import Overlay
from app.agent.session import AgentSession, AGENT_SCHEMA, gates_on_overlay
from app.agent.sessions_log import save_session
from app.ui.sessions_dialog import AgentSessionsDialog



class AgentActionsMixin:
    def run_agent(self, green: bool, goal: str | None = None):
        if not self.current_project:
            QMessageBox.information(self, "Agente", "Abra ou importe um projeto primeiro.")
            return
        goal = (goal or self.prompt.text()).strip()
        if not goal:
            if not green:
                QMessageBox.information(self, "Agente", "Escreva o objetivo no campo de mensagem.")
                return
            goal = "Faça todos os gates (compilação e testes) passarem sem remover testes."
        if self.pending_proposal is not None:
            answer = QMessageBox.question(
                self, "Agente", "Há um DIFF pendente. Descartá-lo e iniciar o agente?")
            if answer != QMessageBox.Yes:
                return
            self.pending_proposal = None
        self.prompt.clear()

        project, stack = self.current_project, self.current_stack
        ctx_tokens, max_tokens = self.ai_router.context_budget("code")
        self.agent_log.setPlainText(
            f"OBJETIVO: {goal}\nModo: {'até ficar verde' if green else 'objetivo'} • "
            f"contexto {ctx_tokens} tokens\n"
        )
        self.center_tabs.setCurrentWidget(self.agent_log)
        self.chat.appendPlainText(f"Você (agente): {goal}")

        def work(task):
            confirmed = []

            generated = [0]

            def on_token(piece):
                # Progresso a cada ~40 pedaços; cancelar interrompe a geração no servidor.
                generated[0] += 1
                if generated[0] % 40 == 0:
                    task.report({"type": "tokens", "count": generated[0]})
                return not task.cancelled

            def chat_fn(prompt):
                generated[0] = 0
                # Confirma API externa uma vez por sessão, não a cada passo.
                if confirmed:
                    return self.ai_router.chat_confirmed_external(
                        prompt, task="code", schema=AGENT_SCHEMA, on_token=on_token)
                answer = self.external_ai.chat(prompt, task="code", schema=AGENT_SCHEMA, on_token=on_token)
                confirmed.append(True)
                return answer

            session = AgentSession(
                chat_fn, Overlay(project),
                gates_fn=gates_on_overlay(stack),
                context_tokens=ctx_tokens, max_tokens=max_tokens,
                green_mode=green, on_event=task.report,
                should_stop=lambda: task.cancelled,
            )
            result = session.run(goal)
            try:
                save_session(project, goal, green, result)
            except OSError:
                pass
            return project, result

        self._run_ai("Agente", work, self._agent_finished, on_progress=self._agent_event,
                     ai_task_name="code")

    def _agent_event(self, event):
        kind = event.get("type")
        if kind == "thinking":
            self._agent_step_no = event["step"]
            self.ai_busy_lbl.setText(f"⏳ Agente: pensando (passo {event['step']})…")
        elif kind == "tokens":
            self.ai_busy_lbl.setText(
                f"⏳ Agente: passo {getattr(self, '_agent_step_no', '?')} — gerando… ~{event['count']} tokens")
        elif kind == "gates":
            self.ai_busy_lbl.setText("⏳ Agente: rodando gates…")
        elif kind == "memory":
            self.agent_log.appendPlainText(f"\n🧠 Memória do projeto: {event['note']}")
        elif kind == "compacted":
            self.agent_log.appendPlainText(
                f"\nℹ Histórico compactado: passos 1-{event['steps']} resumidos para caber no contexto.")
        elif kind == "plan":
            done = sum(d for _, d in event["plan"])
            self.ai_busy_lbl.setText(f"⏳ Agente: plano {done}/{len(event['plan'])} etapas")
        elif kind == "step":
            st = event["step"]
            mark = "✓" if st.ok else "✖"
            text = f"\n{mark} Passo {st.number}: {st.action} {st.args_preview()}"
            if st.thought:
                text += f"\n   💭 {st.thought}"
            obs = st.observation if len(st.observation) <= 1500 else st.observation[:1500] + " […]"
            text += "\n   " + obs.replace("\n", "\n   ")
            self.agent_log.appendPlainText(text)
            self.log(f"[AGENTE] passo {st.number}: {st.action} {'ok' if st.ok else 'erro'}")

    def _agent_finished(self, result):
        project, res = result
        labels = {"finished": "CONCLUÍDO", "max_steps": "LIMITE DE PASSOS",
                  "cancelled": "CANCELADO", "error": "INTERROMPIDO"}
        gates = {True: "verdes", False: "com falhas", None: "não executados"}[res.gates_green]
        self.agent_log.appendPlainText(
            f"\n=== {labels.get(res.status, res.status)} — {res.summary}\n"
            f"Gates: {gates} • Arquivos alterados: {len(res.changes)}"
        )
        self.log(f"[AGENTE] {res.status}: {res.summary}")
        if res.gates_green is not None:
            self.gate_summary.setText("Agente: ✓ verdes" if res.gates_green else "Agente: ✖ falhas")
            self.gate_list.setText("Resultado dos gates do agente, na cópia com as edições pendentes. "
                                   "Depois de aplicar o DIFF, rode os gates para confirmar.")
        if project != self.current_project:
            self.log("[AGENTE] Resultado descartado: o projeto foi trocado.")
            return
        if not res.changes:
            self.chat.appendPlainText(f"Agente: {res.summary} (nenhuma alteração proposta).")
            return
        self.pending_proposal = ChangeProposal(summary=f"Agente: {res.summary}", changes=res.changes, review=res.review)
        self.diff_view.setPlainText(res.diff)
        self.center_tabs.setCurrentWidget(self.diff_view)
        self.chat.appendPlainText(
            f"Agente: {res.summary}\nGates {gates}. {len(res.changes)} arquivo(s) alterado(s). "
            "Revise a aba DIFF e use Aplicar DIFF ou Rejeitar DIFF."
        )

    def open_agent_sessions(self):
        if not self.current_project:
            QMessageBox.information(self, "Sessões do agente", "Abra um projeto primeiro.")
            return
        dlg = AgentSessionsDialog(self.current_project, self)
        dlg.exec()
        if dlg.resume_with:
            goal, green = dlg.resume_with
            self.run_agent(green=green, goal=goal)
