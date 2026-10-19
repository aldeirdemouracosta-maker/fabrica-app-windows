"""Interactive subprocess adapters. Authentication belongs to each official CLI."""
import os
from pathlib import Path
import shutil
import subprocess

AGENTS = {"codex": "codex", "claude": "claude", "gemini": "gemini", "aider": "aider", "aether": "aether"}


def installed_agents():
    return {name: shutil.which(executable) for name, executable in AGENTS.items()}


def run_agent(name: str, project: Path, *, offline=False, model=None, base_url=None) -> int:
    if name not in AGENTS:
        raise ValueError("Agente desconhecido.")
    project = Path(project).resolve()
    if not project.is_dir():
        raise ValueError("Abra uma pasta de projeto existente.")
    if offline:
        # Third-party agents can use their own MCP/network tools, beyond this application's control.
        raise RuntimeError("Modo offline estrito: use o agente integrado. CLIs externos têm rede e políticas próprias.")
    executable = shutil.which(AGENTS[name])
    if not executable:
        raise RuntimeError(f"CLI '{name}' não instalado ou ausente no PATH. Consulte docs/GUIA-TERMINAL.md.")
    args = [executable]
    env = os.environ.copy()
    if name == "aider" and model:
        if os.name == "nt" and any(c in model for c in '&|<>^%!"\r\n'):
            raise ValueError("Nome de modelo inválido para o terminal Windows.")
        args += ["--model", model]
        if base_url:
            env["OLLAMA_API_BASE" if model.startswith("ollama") else "OPENAI_API_BASE"] = base_url
    # No automatic consent, bypass flags, token extraction or shell command concatenation.
    return subprocess.call(args, cwd=project, env=env, shell=False)
