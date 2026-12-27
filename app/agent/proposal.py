from __future__ import annotations
from dataclasses import dataclass, field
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
    # Relatório de verificação (escopo, sintaxe, testes). None = proposta montada à mão,
    # sem verificação; ``EngineeringAgent.propose`` sempre preenche.
    report: object = field(default=None, compare=False, repr=False)
    notes: list = field(default_factory=list, compare=False)
    # Integridade do DIFF interativo, independente do relatório de testes.
    review: tuple[str, dict] | None = field(default=None, compare=False, repr=False)

class ProposalError(RuntimeError):
    pass

# Esquema exigido do modelo (llama.cpp/OpenAI: response_format; Ollama: format).
PROPOSAL_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "changes": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "reason": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "reason", "content"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["summary", "changes"],
    "additionalProperties": False,
}

TRUNCATED_HINT = (
    "A resposta da IA veio cortada antes do fim (limite de tokens da resposta). "
    "Peça uma alteração menor (um arquivo por vez) ou aumente o 'máximo de tokens' "
    "da tarefa em Políticas IA."
)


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
        data = _first_json_object(raw)
        if data is None:
            if _looks_truncated(raw):
                raise ProposalError(TRUNCATED_HINT) from e
            raise ProposalError(f"A IA não retornou JSON válido: {e}") from e
    if not isinstance(data, dict):
        raise ProposalError("A resposta precisa ser um objeto JSON.")
    return data


def parse_proposal(text: str) -> ChangeProposal:
    """Valida a resposta de forma estrita: resposta recebida não é proposta válida.

    Qualquer item malformado invalida a proposta inteira (nada é descartado em silêncio).
    """
    data = extract_json_object(text)

    summary = data.get("summary", "")
    if not isinstance(summary, str):
        raise ProposalError("'summary' precisa ser texto.")
    items = data.get("changes")
    if not isinstance(items, list) or not items:
        raise ProposalError("'changes' precisa ser uma lista com pelo menos uma alteração.")

    changes, seen, notes = [], set(), []
    for n, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ProposalError(f"Alteração {n}: precisa ser um objeto com path e content.")
        path, content, reason = item.get("path"), item.get("content"), item.get("reason", "")
        if not isinstance(path, str) or not path.strip():
            raise ProposalError(f"Alteração {n}: 'path' ausente ou inválido.")
        if not isinstance(content, str):
            raise ProposalError(f"Alteração {n} ({path}): 'content' precisa ser o texto completo do arquivo.")
        if not isinstance(reason, str):
            raise ProposalError(f"Alteração {n} ({path}): 'reason' precisa ser texto.")
        path = path.strip().replace("\\", "/")
        if path in seen:
            raise ProposalError(f"Arquivo repetido na proposta: {path}")
        seen.add(path)
        content, fenced = _strip_code_fence(content)
        if fenced:
            notes.append(f"{path}: cerca de código markdown (```) removida do conteúdo")
        changes.append(FileChange(path=path, content=content, reason=reason.strip()))

    return ChangeProposal(summary=summary.strip(), changes=changes, notes=notes)


def _strip_code_fence(content: str) -> tuple[str, bool]:
    """Modelos pequenos põem o arquivo inteiro dentro de uma cerca ```lang ... ``` no JSON.
    Só remove quando o conteúdo TODO é uma única cerca; o resultado ainda passa pela
    checagem de sintaxe e pelos testes."""
    text = content.strip()
    if text.startswith("```") and text.endswith("```") and text.count("```") == 2 and "\n" in text:
        body = text.split("\n", 1)[1].rsplit("```", 1)[0]
        return (body if body.endswith("\n") else body + "\n"), True
    return content, False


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
