"""Validate standalone executable with isolated state and an optional local model."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile


def main():
    p = argparse.ArgumentParser()
    p.add_argument("binary", type=Path)
    p.add_argument("--model")
    p.add_argument("--project", type=Path, help="Projeto real para regressão da leitura de contexto")
    p.add_argument("--analyze", action="store_true")
    p.add_argument("--report", type=Path)
    args = p.parse_args()
    binary = args.binary.resolve()
    with tempfile.TemporaryDirectory(prefix="fabrica-native-") as temporary:
        root = Path(temporary)
        project = args.project.resolve() if args.project else root / "project"
        if args.project is None:
            project.mkdir()
        prefix = [str(binary), "--home", str(root / "state"), "--project", str(project)]
        def run(*arguments):
            result = subprocess.run([*prefix, *arguments], cwd=root, capture_output=True,
                                    text=True, encoding="utf-8", errors="replace", timeout=180)
            if result.returncode:
                raise RuntimeError(result.stderr or result.stdout)
            return result.stdout.strip()
        report = {"binary": binary.name, "help": bool(run("--help")), "status": run("status")}
        (root / "state/config/task_policies.json").write_text(json.dumps({"policies": [
            {"task": "chat", "max_tokens": 128}, {"task": "analysis", "max_tokens": 128}
        ]}), encoding="utf-8")
        report["offline"] = run("mode", "offline")
        if args.model:
            run("profile-add", "--name", "Native Ollama", "--provider", "ollama",
                "--url", "http://127.0.0.1:11434", "--model", args.model)
            run("use", "Native Ollama")
            report["local_response"] = run("chat", "Write a Python function add(a, b). Only code.")
            if not report["local_response"]:
                raise RuntimeError("Resposta local vazia.")
            if args.analyze:
                report["analysis"] = run("analyze", "Identifique problemas e funcionalidades incompletas.")
                if not report["analysis"]:
                    raise RuntimeError("Análise vazia.")
        if args.report:
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
