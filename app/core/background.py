"""Execução de tarefas bloqueantes (HTTP de IA) fora da thread da interface.

- ``BackgroundTask``: roda uma função numa thread Python e entrega o
  resultado/erro na thread do Qt via sinal. "Cancelar" descarta o resultado
  (uma requisição HTTP em andamento não pode ser interrompida com segurança).
- ``MainThreadConfirmer``: permite que código rodando em thread de fundo
  pergunte algo ao usuário (ex.: confirmar API externa) na thread da UI,
  bloqueando a thread de fundo até a resposta.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot


class BackgroundTask(QObject):
    succeeded = Signal(object)
    failed = Signal(object)
    progress = Signal(object)

    def __init__(self, fn, parent=None, pass_task: bool = False):
        """``pass_task=True`` chama ``fn(task)`` para que ela possa usar
        ``task.report(...)`` e ``task.cancelled``."""
        super().__init__(parent)
        self._fn = fn
        self._pass_task = pass_task
        self._cancelled = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()
        return self

    def cancel(self):
        self._cancelled.set()

    @property
    def cancelled(self) -> bool:
        return self._cancelled.is_set()

    def report(self, event):
        """Envia um evento de progresso para a thread da UI."""
        if not self.cancelled:
            self.progress.emit(event)

    def is_running(self) -> bool:
        return self._thread.is_alive()

    def join(self, timeout=None):
        self._thread.join(timeout)

    def _run(self):
        try:
            result = self._fn(self) if self._pass_task else self._fn()
        except BaseException as e:  # noqa: BLE001 - repassado à UI
            if not self.cancelled:
                self.failed.emit(e)
            return
        if not self.cancelled:
            self.succeeded.emit(result)


class MainThreadConfirmer(QObject):
    """Executa ``ask_fn(request) -> bool`` na thread do objeto (a da UI)."""

    _ask = Signal(object)

    def __init__(self, ask_fn, parent=None):
        super().__init__(parent)
        self._ask_fn = ask_fn
        self._answer = False
        self._lock = threading.Lock()
        self._ask.connect(self._on_ask, Qt.BlockingQueuedConnection)

    def __call__(self, request) -> bool:
        if QThread.currentThread() == self.thread():
            return bool(self._ask_fn(request))
        with self._lock:
            self._ask.emit(request)
            return self._answer

    @Slot(object)
    def _on_ask(self, request):
        self._answer = bool(self._ask_fn(request))
