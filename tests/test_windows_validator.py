
from pathlib import Path
from app.windows.validator import WindowsValidator

def test_validator_runs_on_any_platform():
    root = Path(__file__).resolve().parents[1]
    report = WindowsValidator(root).run()
    assert report.platform
    assert report.checks
    assert report.overall in {"PASS", "WARN", "FAIL", "SKIP"}

def test_required_build_files_present():
    root = Path(__file__).resolve().parents[1]
    report = WindowsValidator(root).run()
    names = {c.name: c for c in report.checks}
    assert names["Estrutura do projeto"].status == "PASS"
    assert names["Arquivos de build"].status == "PASS"
