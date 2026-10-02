from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Signal

from fabrica.agent.agent import Agent, Callbacks
from fabrica.agent.describe import approval_detail, describe_action  # noqa: F401 (reexportados)


class AgentWorker(QObject):
    """
    Roda o agente numa QThread para a janela não travar.
    Pedidos de permissão vão para a thread da interface; o agente espera a resposta.
    """

    text = Signal(str)
    tool = Signal(str, str)
    tool_result = Signal(str, bool, str)
    notice = Signal(str)
    plan = Signal(list)
    approval_needed = Signal(str, str)
    finished = Signal(object)

    def __init__(self, agent: Agent, request: str, auto_approve: bool, images: list[dict] | None = None):
        super().__init__()
        self.agent = agent
        self.request = request
        self.images = images
        self.auto_approve = auto_approve
        self._answer = False
        self._answered = threading.Event()
        agent.cb = Callbacks(
            on_text=self.text.emit,
            on_tool=lambda name, args: self.tool.emit(name, describe_action(name, args)),
            on_tool_result=self.tool_result.emit,
            on_notice=self.notice.emit,
            on_plan=self.plan.emit,
            approve=self._approve,
        )

    def run(self):
        if self.images:
            self.finished.emit(self.agent.run(self.request, self.images))
        else:
            self.finished.emit(self.agent.run(self.request))

    def stop(self):
        self.agent.stop()
        self.answer(False)

    def answer(self, approved: bool):
        self._answer = approved
        self._answered.set()

    def _approve(self, name: str, args: dict) -> bool:
        if self.auto_approve:
            return True
        self._answered.clear()
        if self.agent.stopping:
            return False
        self.approval_needed.emit(name, approval_detail(name, args))
        self._answered.wait()
        return self._answer
