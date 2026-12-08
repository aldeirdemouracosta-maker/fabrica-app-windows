
from __future__ import annotations
from pathlib import Path

from app.agent.context_builder import ContextBuilder
from app.agent.proposal import parse_proposal, ChangeProposal
from app.agent.transaction import ChangeTransaction
from app.memory.store import ProjectMemory
from app.skills.library import SkillLibrary

SYSTEM_INSTRUCTION = """Você é o agente de engenharia do FÁBRICA - APP.
Analise somente o contexto fornecido.
Nunca invente arquivos que não sejam necessários.
Quando solicitado a propor correções, responda SOMENTE JSON válido neste formato:

{
  "summary": "resumo curto",
  "changes": [
    {
      "path": "caminho/relativo.ext",
      "reason": "motivo",
      "content": "conteúdo COMPLETO do arquivo após a alteração"
    }
  ]
}

Regras:
- caminhos sempre relativos ao projeto;
- não use caminhos absolutos;
- não altere .fabrica;
- preserve o máximo possível do código existente;
- não inclua markdown fora do JSON;
- não execute comandos;
- não afirme que testes passaram se não recebeu resultado real.
"""

class EngineeringAgent:
    def __init__(self, ai_client, external_coordinator=None, skills: SkillLibrary | None = None,
                 use_memory: bool = False):
        self.ai = ai_client
        self.external_coordinator = external_coordinator
        self.context_builder = ContextBuilder()
        # Ambos são opt-in: sem eles, os prompts ficam idênticos aos das versões anteriores.
        self.skills = skills
        self.use_memory = use_memory

    def _extra_context(self, project_root: Path, request: str) -> str:
        parts = []
        if self.skills:
            parts.append(self.skills.render(self.skills.select(request)))
        if self.use_memory:
            parts.append(ProjectMemory(project_root).render(request))
        extra = "\n".join(p for p in parts if p)
        return f"\n{extra}\n" if extra else ""

    def _remember(self, project_root: Path, kind: str, text: str) -> None:
        if self.use_memory:
            try:
                ProjectMemory(project_root).add(kind, text)
            except OSError:
                pass  # memória é auxiliar: nunca deve quebrar a análise

    def analyze(self, project_root: Path, request: str = "Analise o projeto e aponte riscos e próximos passos.") -> str:
        context = self.context_builder.build(project_root, request)
        prompt = (
            "Você é um engenheiro de software local-first.\n\n"
            f"PEDIDO:\n{request}\n\n"
            f"{self._extra_context(project_root, request)}"
            f"CONTEXTO DO PROJETO:\n{context}\n\n"
            "Responda de forma objetiva com achados, riscos e próximos passos."
        )
        if self.external_coordinator:
            return self.external_coordinator.chat(prompt, task="analysis")
        return self.ai.chat(prompt, task="analysis")

    def propose(self, project_root: Path, request: str, task: str = "fix") -> ChangeProposal:
        context = self.context_builder.build(project_root, request)
        prompt = (
            SYSTEM_INSTRUCTION
            + "\n\nPEDIDO DO USUÁRIO:\n" + request
            + self._extra_context(project_root, request)
            + "\n\nCONTEXTO DO PROJETO:\n" + context
        )
        if self.external_coordinator:
            raw = self.external_coordinator.chat(prompt, task=task)
        else:
            raw = self.ai.chat(prompt, task=task)
        proposal = parse_proposal(raw)
        self._remember(project_root, "decision", f"Proposta para '{request[:120]}': {proposal.summary}")
        return proposal

    def preview_diff(self, project_root: Path, proposal: ChangeProposal) -> str:
        tx = ChangeTransaction(project_root)
        return tx.preview(proposal.changes)

    def apply(self, project_root: Path, proposal: ChangeProposal) -> str:
        tx = ChangeTransaction(project_root)
        return tx.apply(proposal.changes, proposal.summary)

    def rollback(self, project_root: Path, tx_id: str):
        ChangeTransaction(project_root).rollback(tx_id)
