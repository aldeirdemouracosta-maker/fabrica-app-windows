
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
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

TRUNCATED_HINT = (
    "A resposta da IA veio cortada antes do fim (limite de tokens da resposta). "
    "Peça uma alteração menor (um arquivo por vez) ou aumente o 'máximo de tokens' "
    "da tarefa em Políticas IA."
)


def parse_proposal(text: str) -> ChangeProposal:
    raw = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()

    # Accept raw JSON or fenced JSON.
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S | re.I)
    if fenced:
        raw = fenced.group(1)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        data = _first_json_object(raw)
        if data is None:
            if _looks_truncated(raw):
                raise ProposalError(TRUNCATED_HINT) from e
            raise ProposalError(f"A IA não retornou JSON válido: {e}") from e

    if not isinstance(data, dict):
        raise ProposalError("A proposta precisa ser um objeto JSON.")

    summary = str(data.get("summary", "")).strip()
    items = data.get("changes", [])
    if not isinstance(items, list):
        raise ProposalError("'changes' precisa ser uma lista.")

    changes = []
    for item in items:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path", "")).strip().replace("\\", "/")
        content = item.get("content", "")
        reason = str(item.get("reason", "")).strip()
        if not path or not isinstance(content, str):
            continue
        changes.append(FileChange(path=path, content=content, reason=reason))

    if not changes:
        raise ProposalError("A proposta não contém alterações de arquivos.")

    return ChangeProposal(summary=summary, changes=changes)


def _first_json_object(text: str):
    """Modelos locais às vezes escrevem uma frase antes/depois do JSON."""
    decoder = json.JSONDecoder()
    start = text.find("{")
    while start != -1:
        try:
            data, _ = decoder.raw_decode(text, start)
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
        start = text.find("{", start + 1)
    return None


def _looks_truncated(text: str) -> bool:
    body = text.strip().removesuffix("```").rstrip()
    return body.startswith(("{", "```")) and not body.endswith("}")


def extract_json_object(text: str) -> dict:
    """Objeto JSON de uma resposta do modelo (tolera <think>, cercas e texto em volta)."""
    raw = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S | re.I).strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S | re.I)
    if fenced:
        raw = fenced.group(1)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        data = _first_json_object(raw)
        if data is None:
            raise ProposalError(f"A IA não retornou JSON válido: {e}") from e
    if not isinstance(data, dict):
        raise ProposalError("A resposta precisa ser um objeto JSON.")
    return data
