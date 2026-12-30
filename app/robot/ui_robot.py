"""Robô de teste visível: abre a janela do Fábrica, clica em cada botão e item de menu
destacando o que está fazendo, e grava um relatório.

Roda num processo próprio e isolado: dados e projeto descartáveis, IA simulada, rede e
abertura de programas externos bloqueadas. Ele ABRE e FECHA os diálogos, mas não aperta os
botões que ficam dentro deles.

Uso: ``Fabrica-App.exe --robo`` (ou ``python run.py --robo``).
Opções: ``--auto`` fecha no fim; ``--delay=MS``; ``--report=ARQUIVO``.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback
import zipfile
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, QEventLoop, QProcess, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QMessageBox, QPlainTextEdit,
                               QPushButton, QTextEdit, QVBoxLayout, QWidget, QLabel)

SKIPPED = {
    "Validar Windows": "executa ferramentas sobre a instalação do próprio app",
    "Robô de teste (visível)…": "é o próprio robô",
}
# Testados em cenários próprios, com o estado que cada um precisa.
SCENARIO_BUTTONS = {"▧ Abrir projeto", "📁 Importar ZIP", "Aplicar DIFF", "Rejeitar DIFF", "Rollback",
                    "Executar gates", "Cancelar execução", "Cancelar IA"}
ORIGINAL = "def soma(a, b):\n    return a + b\n"
CHANGED = "def soma(a, b):\n    # alterado pelo robô\n    return a + b\n"


@dataclass
class Result:
    control: str
    status: str          # OK | FALHA | PULADO
    detail: str


def _sample_project(root: Path) -> Path:
    project = root / "projeto-robo"
    (project / "tests").mkdir(parents=True)
    (project / "calc.py").write_bytes(ORIGINAL.encode())
    (project / "tests" / "test_calc.py").write_text(
        "from calc import soma\n\ndef test_soma():\n    assert soma(2, 2) == 4\n", encoding="utf-8")
    (project / "README.md").write_text("# Projeto descartável do robô\n", encoding="utf-8")
    return project


class _Blocked(Exception):
    pass


def _install_guards(events: list[str], project: Path, zip_path: Path, out_dir: Path, fake: dict):
    """Isola o processo do robô: sem rede, sem programas externos, IA simulada."""
    import requests
    from app.agent.proposal import PROPOSAL_SCHEMA
    from app.agent.session import AGENT_SCHEMA
    from app.ai.client import LocalAIClient
    from app.ai.router import AIRouter

    def no_network(*_a, **_k):
        raise requests.ConnectionError("rede bloqueada pelo robô de teste")

    requests.sessions.Session.request = no_network

    def external(*args, **_k):
        events.append(f"abertura externa bloqueada: {args[0] if args else ''}")
        return True

    QDesktopServices.openUrl = staticmethod(external)
    QProcess.startDetached = staticmethod(external)
    if hasattr(os, "startfile"):
        os.startfile = external

    QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(project))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (str(zip_path), ""))
    QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
    QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(out_dir / "exportado"), ""))

    def chat(_self, prompt, task="chat", schema=None, on_token=None):
        while fake["slow"]:
            if on_token is not None and on_token("…") is False:
                break
            time.sleep(0.05)
        if schema == AGENT_SCHEMA:
            answer = json.dumps({"thought": "teste", "action": "finish", "summary": "Robô: nada a alterar."})
        elif schema == PROPOSAL_SCHEMA:
            answer = json.dumps({"summary": "proposta do robô", "changes": [
                {"path": "calc.py", "content": CHANGED, "reason": "teste"}]})
        else:
            answer = "Resposta simulada do robô de teste."
        if on_token is not None:
            on_token(answer)
        return answer

    AIRouter.chat = chat
    AIRouter.chat_confirmed_external = chat
    LocalAIClient.health = lambda _self: True


class Robot:
    def __init__(self, app, win, project: Path, events: list[str], fake: dict, delay_ms: int):
        self.app, self.win, self.project = app, win, project
        self.events, self.fake, self.delay = events, fake, max(0, delay_ms)
        self.results: list[Result] = []
        self.errors: list[str] = []
        self.accept_questions = False
        self._modal = (None, 0.0)

        self.panel = QWidget(None, Qt.Window | Qt.WindowStaysOnTopHint)
        self.panel.setWindowTitle("Robô de teste — acompanhando")
        layout = QVBoxLayout(self.panel)
        self.now = QLabel("Preparando…")
        self.now.setWordWrap(True)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        layout.addWidget(self.now)
        layout.addWidget(self.view)
        self.panel.resize(460, 620)
        screen = app.primaryScreen().availableGeometry()
        self.panel.move(screen.right() - 480, screen.top() + 60)
        self.panel.show()

        self.watcher = QTimer()
        self.watcher.timeout.connect(self._watch_dialogs)
        self.watcher.start(50)

    # ----- infraestrutura -----

    def pause(self, ms: int | None = None):
        loop = QEventLoop()
        QTimer.singleShot(self.delay if ms is None else ms, loop.quit)
        loop.exec()

    def wait_idle(self, timeout_s: float = 90) -> bool:
        end = time.monotonic() + timeout_s
        def busy():
            doctor = getattr(self.win, "_doctor_task", None)
            return (self.win.ai_task is not None or self.win.gate_thread is not None
                    or (doctor is not None and doctor.is_running()))

        while busy():
            if time.monotonic() > end:
                return False
            self.pause(50)
        return True

    def _watch_dialogs(self):
        """Mostra cada diálogo pelo tempo de uma pausa e então o responde/fecha."""
        box = QApplication.activeModalWidget()
        if box is None:
            self._modal = (None, 0.0)
            return
        if self._modal[0] is not box:
            self._modal = (box, time.monotonic())
            self.events.append(f"diálogo: {box.windowTitle() or type(box).__name__}")
            return
        if time.monotonic() - self._modal[1] < self.delay / 1000:
            return
        self._close_dialog(box)
        self._modal = (None, 0.0)

    def _close_dialog(self, box):
        if isinstance(box, QMessageBox):
            order = ([QMessageBox.Yes] if self.accept_questions else [QMessageBox.No]) + [
                QMessageBox.Ok, QMessageBox.Cancel, QMessageBox.Close]
            for choice in order:
                button = box.button(choice)
                if button is not None:
                    button.click()
                    return
        if isinstance(box, QDialog):
            box.reject()
        else:
            box.close()

    def _snapshot(self) -> str:
        parts = [w.toPlainText() for kind in (QPlainTextEdit, QTextEdit) for w in self.win.findChildren(kind)]
        parts += [w.text() for w in self.win.findChildren(QLabel)]
        return "\x00".join(parts)

    def note(self, control: str, status: str, detail: str):
        self.results.append(Result(control, status, detail))
        mark = {"OK": "✔", "FALHA": "✘", "PULADO": "–"}[status]
        self.view.appendPlainText(f"{mark} {control}: {detail}")

    def step(self, control: str, action, check=None):
        """Executa uma ação, espera o app sossegar e registra o que aconteceu."""
        self.now.setText(f"Testando: {control}")
        self.pause()
        self.errors.clear()
        start_events, before = len(self.events), self._snapshot()
        try:
            action()
            idle = self.wait_idle()
            self.pause(100)
            for w in QApplication.topLevelWidgets():
                if isinstance(w, QDialog) and w.isVisible():
                    self.events.append(f"janela: {w.windowTitle()}")
                    w.close()
            problem = "" if idle else "não terminou em 90 s"
            if not problem and self.errors:
                problem = self.errors[0]
            if not problem and check is not None:
                problem = check() or ""
        except Exception as exc:  # o robô segue para o próximo controle
            problem = f"{type(exc).__name__}: {exc}"
        seen = self.events[start_events:]
        if problem:
            self.note(control, "FALHA", "; ".join([problem] + seen))
        elif seen:
            self.note(control, "OK", "; ".join(seen))
        else:
            changed = before != self._snapshot()
            self.note(control, "OK", "a tela mudou" if changed else "sem efeito visível")

    def click(self, button: QPushButton):
        if not button.isVisible() or not button.isEnabled():
            raise RuntimeError("botão oculto ou desabilitado")
        style = button.styleSheet()
        button.setStyleSheet(style + "QPushButton{border:3px solid #ffd400;}")
        self.pause()
        button.setStyleSheet(style)
        button.click()

    def button(self, text: str) -> QPushButton:
        for b in self.win.findChildren(QPushButton):
            if b.text() == text:
                return b
        raise RuntimeError(f"botão '{text}' não existe na janela")

    # ----- cenários -----

    def run(self):
        self.step("▧ Abrir projeto", lambda: self.click(self.button("▧ Abrir projeto")),
                  lambda: None if self.win.current_project else "o projeto não abriu")
        self.step("Abrir arquivo no editor",
                  lambda: self.win.editor_tabs.open_file(Path(self.win.current_project) / "calc.py"))
        self._every_button()
        self._every_menu_action()
        self._diff_cycle()
        self._gates()
        self._cancel_ai()
        self.step("📁 Importar ZIP", lambda: self.click(self.button("📁 Importar ZIP")))

    def _every_button(self):
        for b in list(self.win.findChildren(QPushButton)):
            name = b.text()
            if name in SCENARIO_BUTTONS or not name or b.menu() is not None:
                continue
            if name in SKIPPED:
                self.note(name, "PULADO", SKIPPED[name])
                continue
            if not b.isVisible() or not b.isEnabled():
                self.note(name, "PULADO", "oculto ou desabilitado neste estado")
                continue
            self.win.pending_proposal = None
            self.win.prompt.setText("Descreva o projeto")
            self.step(name, lambda b=b: self.click(b))

    def _every_menu_action(self):
        def walk(menu, prefix, opener):
            for action in menu.actions():
                if action.isSeparator():
                    continue
                if action.menu() is not None:
                    walk(action.menu(), f"{prefix}{action.text()} › ", opener)
                    continue
                name = prefix + action.text()
                if action.text() in SKIPPED:
                    self.note(name, "PULADO", SKIPPED[action.text()])
                    continue

                def trigger(menu=menu, action=action):
                    menu.popup(opener.mapToGlobal(opener.rect().bottomLeft()))
                    menu.setActiveAction(action)
                    self.pause()
                    menu.close()
                    action.trigger()

                self.win.pending_proposal = None
                self.step(name, trigger)

        for b in self.win.findChildren(QPushButton):
            if b.menu() is not None:
                walk(b.menu(), f"{b.text()} › ", b)

    def _diff_cycle(self):
        from app.agent.proposal import parse_proposal
        target = Path(self.win.current_project) / "calc.py"
        target.write_bytes(ORIGINAL.encode())

        def propose():
            self.win.pending_proposal = parse_proposal(json.dumps({"summary": "robô", "changes": [
                {"path": "calc.py", "content": CHANGED, "reason": "teste"}]}))

        propose()
        self.accept_questions = True
        self.step("Aplicar DIFF", lambda: self.click(self.button("Aplicar DIFF")),
                  lambda: None if target.read_bytes() == CHANGED.encode() else "o arquivo não foi alterado")
        self.step("Rollback", lambda: self.click(self.button("Rollback")),
                  lambda: None if target.read_bytes() == ORIGINAL.encode() else "o arquivo não voltou ao original")
        self.accept_questions = False
        propose()
        self.step("Rejeitar DIFF", lambda: self.click(self.button("Rejeitar DIFF")),
                  lambda: None if self.win.pending_proposal is None and target.read_bytes() == ORIGINAL.encode()
                  else "a proposta não foi descartada")

    def _gates(self):
        self.step("Executar gates", lambda: self.click(self.button("Executar gates")))

    def _cancel_ai(self):
        def start_and_cancel():
            self.fake["slow"] = True
            try:
                self.click(self.button("Analisar projeto"))
                self.pause(400)
                self.click(self.button("Cancelar IA"))
            finally:
                self.fake["slow"] = False
            self.pause(300)

        self.win.pending_proposal = None
        self.step("Cancelar IA", start_and_cancel,
                  lambda: None if self.win.ai_task is None else "a tarefa de IA continuou ativa")

    # ----- relatório -----

    def report(self) -> str:
        total = {s: sum(r.status == s for r in self.results) for s in ("OK", "FALHA", "PULADO")}
        lines = ["# Relatório do robô de teste", "",
                 f"{total['OK']} OK · {total['FALHA']} FALHA · {total['PULADO']} PULADO", "",
                 "IA simulada, rede bloqueada, projeto descartável. Botões dentro de diálogos não são testados.",
                 "", "| Controle | Resultado | Detalhe |", "|---|---|---|"]
        for r in self.results:
            detail = r.detail.replace("|", "/").replace("\n", " ")
            lines.append(f"| {r.control.replace('|', '/')} | {r.status} | {detail} |")
        return "\n".join(lines) + "\n"


def _option(argv, name, default):
    return next((a.split("=", 1)[1] for a in argv if a.startswith(f"--{name}=")), default)


def run_robot(argv: list[str]) -> int:
    from app.core.paths import default_paths

    auto = "--auto" in argv
    delay = int(_option(argv, "delay", "700"))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    report_path = Path(_option(argv, "report", default_paths().logs_dir / f"robo-{stamp}.md")).resolve()
    root = Path(tempfile.mkdtemp(prefix="fabrica-robo-"))
    os.environ["FABRICA_HOME"] = str(root / "dados")   # nada toca nos seus dados reais
    project = _sample_project(root)
    zip_path = root / "exemplo.zip"
    with zipfile.ZipFile(zip_path, "w") as z:
        z.writestr("app.py", "print('zip do robô')\n")

    QApplication.setAttribute(Qt.AA_DontUseNativeDialogs, True)
    app = QApplication.instance() or QApplication(sys.argv)
    events: list[str] = []
    fake = {"slow": False}
    _install_guards(events, project, zip_path, root, fake)

    from app.ui.main_window import MainWindow
    for name in ("_show_onboarding_if_needed", "_warn_previous_unclean_exit",
                 "_restore_previous_session", "_auto_check_updates"):
        setattr(MainWindow, name, lambda self, *a, **k: None)
    win = MainWindow(default_paths().ensure())
    win.timer.stop()
    win.health_timer.stop()
    win.showMaximized()

    robot = Robot(app, win, project, events, fake, delay)

    def on_error(exc_type, exc, tb):
        robot.errors.append(f"{exc_type.__name__}: {exc}")
        if sys.stderr:
            traceback.print_exception(exc_type, exc, tb)

    sys.excepthook = on_error
    robot.pause()
    try:
        robot.run()
    except Exception as exc:
        robot.note("robô", "FALHA", f"interrompido: {type(exc).__name__}: {exc}")

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(robot.report(), encoding="utf-8")
    failed = any(r.status == "FALHA" for r in robot.results)
    summary = f"Terminado. Relatório: {report_path}"
    robot.now.setText(summary)
    robot.view.appendPlainText("\n" + summary)
    if sys.stdout:
        # Console do Windows (cp1252) não tem os símbolos dos botões: nunca falhar por isso.
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(errors="replace")
        print(robot.report())
    if auto:
        if sys.stdout:
            sys.stdout.flush()
        os._exit(1 if failed else 0)   # sem esperar threads residuais do processo descartável
    robot.watcher.stop()               # daqui em diante a janela é sua
    app.exec()
    return 1 if failed else 0
