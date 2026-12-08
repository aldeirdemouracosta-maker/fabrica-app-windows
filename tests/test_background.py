import threading
import time

import pytest
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from app.core.background import BackgroundTask, MainThreadConfirmer


@pytest.fixture(scope="module")
def qapp():
    # QApplication (e não QCoreApplication): os testes de janela rodam no mesmo processo.
    return QApplication.instance() or QApplication([])


def _wait(qapp, predicate, timeout_s=5.0):
    deadline = time.monotonic() + timeout_s
    while not predicate() and time.monotonic() < deadline:
        qapp.processEvents(QEventLoop.AllEvents, 50)
        time.sleep(0.01)
    return predicate()


def test_task_runs_off_main_thread_and_delivers_result(qapp):
    main = threading.get_ident()
    got = []
    task = BackgroundTask(lambda: threading.get_ident())
    task.succeeded.connect(got.append)
    task.start()
    assert _wait(qapp, lambda: got)
    assert got[0] != main


def test_task_delivers_error(qapp):
    errors = []

    def boom():
        raise ValueError("falhou")

    task = BackgroundTask(boom)
    task.failed.connect(errors.append)
    task.start()
    assert _wait(qapp, lambda: errors)
    assert isinstance(errors[0], ValueError)


def test_event_loop_keeps_running_during_slow_task(qapp):
    ticks = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start(20)
    done = []
    task = BackgroundTask(lambda: time.sleep(0.5) or "ok")
    task.succeeded.connect(done.append)
    task.start()
    assert _wait(qapp, lambda: done)
    timer.stop()
    assert len(ticks) >= 5  # a "interface" continuou processando eventos


def test_cancel_discards_result(qapp):
    got = []
    task = BackgroundTask(lambda: time.sleep(0.2) or "tarde")
    task.succeeded.connect(got.append)
    task.start()
    task.cancel()
    task.join()
    qapp.processEvents()
    assert got == []


def test_confirmer_asks_on_main_thread_from_background(qapp):
    asked_on = []

    def ask(request):
        asked_on.append(threading.get_ident())
        return request == "sim"

    confirmer = MainThreadConfirmer(ask)
    answers = []
    task = BackgroundTask(lambda: (confirmer("sim"), confirmer("não")))
    task.succeeded.connect(answers.append)
    task.start()
    assert _wait(qapp, lambda: answers)
    assert answers[0] == (True, False)
    assert set(asked_on) == {threading.get_ident()}


def test_confirmer_direct_call_on_main_thread(qapp):
    confirmer = MainThreadConfirmer(lambda r: True)
    assert confirmer("x") is True


def test_progress_events_reach_main_thread(qapp):
    events, done = [], []

    def work(task):
        for i in range(3):
            task.report(i)
        return "fim"

    task = BackgroundTask(work, pass_task=True)
    task.progress.connect(events.append)
    task.succeeded.connect(done.append)
    task.start()
    assert _wait(qapp, lambda: done)
    qapp.processEvents()
    assert events == [0, 1, 2]
