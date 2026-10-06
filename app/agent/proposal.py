
from __future__ import annotations
from dataclasses import dataclass
import json
import re

@dataclass
class FileChange:
    path: str
    content: str
    reason: str = ""

@dataclass
class ChangeProposal:
    summary: str
    changes: list[FileChange]

class ProposalError(RuntimeError):
    pass


def extract_json_object(text: str) -> dict:
    """Extrai um objeto JSON da resposta do modelo (tolera <think>, cercas e texto em volta)."""
    raw = (text or "").strip()
    # Modelos com raciocínio (ex.: Qwen3, DeepSeek-R1) podem emitir <think>...</think>.
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.S | re.I).strip()

    # Accept raw JSON or fenced JSON.
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S | re.I)
    if fenced:
        raw = fenced.group(1)
    elif not raw.startswith("{") and "{" in raw and "}" in raw:
        # Texto antes/depois do JSON: pega do primeiro "{" ao último "}".
        raw = raw[raw.index("{"):raw.rindex("}") + 1]

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ProposalError(f"A IA não retornou JSON válido: {e}") from e
    if not isinstance(data, dict):
        raise ProposalError("A resposta precisa ser um objeto JSON.")
    return data
