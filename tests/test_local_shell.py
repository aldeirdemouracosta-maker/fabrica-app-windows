import threading
import time

from app.core.local_shell import run_shell


def test_runs_in_project_and_captures_output(tmp_path):
    (tmp_path / "a.txt").write_text("oi")
    r = run_shell("ls && echo erro >&2 && exit 3", str(tmp_path))
    assert r.returncode == 3 and "a.txt" in r.output and "erro" in r.output


def test_cancel_kills_command(tmp_path):
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    t0 = time.time()
    r = run_shell("sleep 30", str(tmp_path), should_stop=stop.is_set)
    assert r.cancelled and time.time() - t0 < 5


def test_result_for_ai_masks_secrets(tmp_path):
    r = run_shell("echo OPENAI_API_KEY=sk-abcdefghijklmnopqrstuvwxyz123456", str(tmp_path))  # fabrica:allow-secret
    text = r.for_ai("por que falhou?")
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in text  # fabrica:allow-secret
    assert "por que falhou?" in text and "código de saída 0" in text
