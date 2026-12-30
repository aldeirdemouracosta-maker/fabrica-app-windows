import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_visible_robot_clicks_every_control_without_failures(tmp_path):
    """Roda em processo separado, como o usuário roda, sem tela e sem pausas."""
    report = tmp_path / "robo.md"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    proc = subprocess.run([sys.executable, str(ROOT / "run.py"), "--robo", "--auto", "--delay=30",
                           f"--report={report}"], env=env, cwd=tmp_path, timeout=400,
                          capture_output=True)
    text = report.read_text(encoding="utf-8")
    assert proc.returncode == 0, text
    assert "0 FALHA" in text
    for control in ("Aplicar DIFF", "Rollback", "Rejeitar DIFF", "Executar gates", "Cancelar IA",
                    "IA / APIs", "Políticas IA…", "📁 Importar ZIP"):
        assert control in text, control
