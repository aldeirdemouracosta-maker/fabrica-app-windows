"""Explicit local-only smoke. Uses a temporary configuration, no user's settings."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.cli import TerminalApp
from app.ai.profiles import AIProfile
from app.ai.task_policy import TaskPolicy


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fabrica-local-") as temporary:
        root = Path(temporary)
        project = root / "sample"
        project.mkdir()
        app = TerminalApp(root / "state", project)
        profile = AIProfile.create("Smoke Ollama", "ollama", "http://127.0.0.1:11434", args.model)
        app.profiles.upsert(profile)
        app.profiles.set_active(profile.id)
        app.execute("/modo offline")
        app.router.task_policy_manager.set(TaskPolicy(task="chat", max_tokens=128))
        started = time.perf_counter()
        response = app.ai.chat("Write a Python function add(a, b) returning their sum. Only code.")
        if not response.strip():
            raise RuntimeError("Servidor retornou resposta vazia.")
        print(json.dumps({"model": args.model, "offline": True,
                          "duration_s": round(time.perf_counter() - started, 2),
                          "response": response}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
