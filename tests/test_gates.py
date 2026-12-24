
from pathlib import Path
import tempfile

from app.gates.runner import GateRunner, summarize_results

def test_detect_python_gates():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "tests").mkdir()
        gates = GateRunner().detect_gates(root, "Python / PySide6")
        assert "security_check" in gates
        assert "python_compile" in gates
        assert "pytest" in gates

def test_security_gate_passes_simple_project():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "a.py").write_text("print('ok')\n", encoding="utf-8")
        result = GateRunner().run_gate(root, "security_check")
        assert result.status == "PASS"

def test_security_gate_flags_risky_extension():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "strange.scr").write_text("x", encoding="utf-8")
        result = GateRunner().run_gate(root, "security_check")
        assert result.status == "FAIL"

def test_python_compile_pass():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "ok.py").write_text("x = 1\n", encoding="utf-8")
        result = GateRunner(timeout_s=10).run_gate(root, "python_compile")
        assert result.status == "PASS"

def test_python_compile_fail():
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "bad.py").write_text("def broken(:\n", encoding="utf-8")
        result = GateRunner(timeout_s=10).run_gate(root, "python_compile")
        assert result.status == "FAIL"

def test_summary():
    class R:
        def __init__(self, status): self.status = status
    s = summarize_results([R("PASS"), R("PASS"), R("FAIL"), R("SKIP")])
    assert s["PASS"] == 2
    assert s["FAIL"] == 1
    assert s["SKIP"] == 1
    assert s["total"] == 4


def test_conclusion_score_ignores_skip_and_counts_errors():
    from app.gates.runner import GateResult, conclusion_score

    def R(status):
        return GateResult("g", status, [], 0, 0.0, "")

    assert conclusion_score([]) is None
    assert conclusion_score([R("SKIP"), R("SKIP")]) is None
    assert conclusion_score([R("PASS"), R("SKIP")]) == 100
    assert conclusion_score([R("PASS"), R("FAIL"), R("ERROR"), R("SKIP")]) == 33
