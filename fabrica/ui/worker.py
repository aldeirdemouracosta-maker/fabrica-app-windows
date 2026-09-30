from __future__ import annotations

import json
import threading

from PySide6.QtCore import QObject, Signal

from fabrica.agent.agent import Agent, Callbacks


def describe_action(name: str, args: dict) -> str:
    if name == "run_command":
        return args.get("command", "")
    if name == "search":
        return args.get("pattern", "")
    if "path" in args:
        return args["path"]
    return json.dumps(args, ensure_ascii=False)[:200]


def approval_detail(name: str, args: dict) -> str:
    if name == "write_file":
        return f"{args['path']}\n\n{args['content'][:4000]}"
    if name == "edit_file":
        return (f"{args['path']}\n\n--- antes ---\n{args['old_text'][:2000]}"
                f"\n\n--- depois ---\n{args['new_text'][:2000]}")
    return describe_action(name, args)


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
