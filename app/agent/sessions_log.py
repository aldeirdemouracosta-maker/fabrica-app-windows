"""Registro das sessões do agente em <projeto>/.fabrica/sessions/ (ideia do Aether Agent:
retomar trabalho e exportar um relatório "handoff" com segredos mascarados)."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import json
import time

from app.history.checkpoints import unique_id
from app.privacy.redaction import redact_secrets

MAX_SESSIONS = 50
LABELS = {"finished": "concluída", "max_steps": "limite de passos",
          "cancelled": "cancelada", "error": "interrompida"}


def sessions_dir(project_root) -> Path:
    return Path(project_root) / ".fabrica" / "sessions"


def save_session(project_root, goal: str, green: bool, result) -> Path:
    d = sessions_dir(project_root)
    d.mkdir(parents=True, exist_ok=True)
    data = {
        "id": "", "when": time.strftime("%Y-%m-%d %H:%M"), "goal": goal, "green_mode": green,
        "status": result.status, "summary": result.summary, "gates_green": result.gates_green,
        "changed_files": [c.path for c in result.changes], "diff": result.diff[:200000],
        "steps": [asdict(s) for s in result.steps],
    }
    path = d / f"{unique_id(d, 'sessao')}.json"
    data["id"] = path.stem
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for old in sorted(d.glob("*.json"))[:-MAX_SESSIONS]:
        old.unlink(missing_ok=True)
    return path


def list_sessions(project_root) -> list[dict]:
    out = []
    for p in sorted(sessions_dir(project_root).glob("*.json"), reverse=True):
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return out


def to_markdown(session: dict, redact: bool = True) -> str:
    lines = [
        f"# Sessão do agente — {session.get('when', '')}",
        "", f"**Objetivo:** {session.get('goal', '')}",
        f"**Resultado:** {LABELS.get(session.get('status'), session.get('status'))} — {session.get('summary', '')}",
        f"**Gates:** {({True: 'verdes', False: 'com falhas'}).get(session.get('gates_green'), 'não executados')}",
        f"**Arquivos alterados:** {', '.join(session.get('changed_files') or []) or 'nenhum'}",
        "", "## Passos",
    ]
    for s in session.get("steps", []):
        mark = "✓" if s.get("ok") else "✖"
        obs = (s.get("observation") or "")[:1500]
        lines += [f"### {mark} {s.get('number')}. {s.get('action')}",
                  f"_{s.get('thought', '')}_" if s.get("thought") else "",
                  "```", obs, "```"]
    if session.get("diff"):
        lines += ["", "## DIFF proposto", "```diff", session["diff"][:50000], "```"]
    text = "\n".join(lines) + "\n"
    return redact_secrets(text)[0] if redact else text


def resume_goal(session: dict) -> str:
    """Objetivo para retomar uma sessão, com o que já foi feito como contexto."""
    done = [f"{s.get('action')} {json.dumps(s.get('args') or {}, ensure_ascii=False)[:120]}"
            for s in session.get("steps", []) if s.get("ok")][-12:]
    return (f"{session.get('goal', '')}\n\nCONTINUAÇÃO de uma sessão anterior "
            f"({LABELS.get(session.get('status'), session.get('status'))}: {session.get('summary', '')}). "
            "As edições anteriores NÃO foram aplicadas, a menos que o usuário tenha aplicado o DIFF. "
            "Passos que funcionaram antes:\n- " + ("\n- ".join(done) if done else "(nenhum)"))
