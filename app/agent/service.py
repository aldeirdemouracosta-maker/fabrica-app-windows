
from __future__ import annotations
from pathlib import Path

from app.agent.context_builder import ContextBuilder
from app.agent.proposal import parse_proposal, ChangeProposal, ProposalError, PROPOSAL_SCHEMA
from app.agent.transaction import ChangeTransaction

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

# Estimativa conservadora para código: ~3 caracteres por token.
CHARS_PER_TOKEN = 3
DEFAULT_CONTEXT_CHARS = 60000


class EngineeringAgent:
    def __init__(self, ai_client, external_coordinator=None):
        self.ai = ai_client
        self.external_coordinator = external_coordinator
        self.context_builder = ContextBuilder()
        self.last_context_note = ""

    def _chat(self, prompt: str, task: str, schema=None) -> str:
        target = self.external_coordinator or self.ai
        if schema is not None:
            return target.chat(prompt, task=task, schema=schema)
        return target.chat(prompt, task=task)

    def _context_chars(self, task: str, fixed_text: str) -> int:
        """Quanto contexto de projeto cabe, descontando resposta e instruções."""
        budget_fn = getattr(self.ai, "context_budget", None)
        if budget_fn is None:
            return DEFAULT_CONTEXT_CHARS
        try:
            ctx_tokens, max_tokens = budget_fn(task)
        except Exception:
            return DEFAULT_CONTEXT_CHARS
        free_tokens = ctx_tokens - max_tokens - len(fixed_text) // CHARS_PER_TOKEN - 256
        return max(2000, free_tokens * CHARS_PER_TOKEN)

    def _build_context(self, project_root: Path, request: str, task: str, fixed_text: str) -> str:
        limit = self._context_chars(task, fixed_text)
        context = self.context_builder.build(project_root, request, max_total_chars=limit)
        cb = self.context_builder
        if cb.last_skipped or cb.last_cut_files:
            self.last_context_note = (
                f"Contexto limitado a ~{limit // 1000}k caracteres pela janela do modelo: "
                f"{cb.last_included} arquivo(s) enviados, {cb.last_skipped} deixado(s) de fora, "
                f"{cb.last_cut_files} cortado(s)."
            )
        else:
            self.last_context_note = ""
        return context

    def analyze(self, project_root: Path, request: str = "Analise o projeto e aponte riscos e próximos passos.") -> str:
        header = (
            "Você é um engenheiro de software local-first.\n\n"
            f"PEDIDO:\n{request}\n\n"
        )
        footer = "\n\nResponda de forma objetiva com achados, riscos e próximos passos."
        context = self._build_context(project_root, request, "analysis", header + footer)
        prompt = header + f"CONTEXTO DO PROJETO:\n{context}" + footer
        return self._chat(prompt, "analysis")

    def propose(self, project_root: Path, request: str) -> ChangeProposal:
        header = SYSTEM_INSTRUCTION + "\n\nPEDIDO DO USUÁRIO:\n" + request
        context = self._build_context(project_root, request, "fix", header)
        prompt = header + "\n\nCONTEXTO DO PROJETO:\n" + context
        raw = self._chat(prompt, "fix", schema=PROPOSAL_SCHEMA)
        try:
            return parse_proposal(raw)
        except ProposalError as first_error:
            # Uma nova tentativa, explicando o erro ao modelo.
            retry = (
                prompt
                + "\n\nATENÇÃO: sua resposta anterior foi recusada ("
                + str(first_error)
                + "). Responda SOMENTE com o objeto JSON no formato exigido, "
                "com pelo menos um item em \"changes\"."
            )
            raw = self._chat(retry, "fix", schema=PROPOSAL_SCHEMA)
            return parse_proposal(raw)

    def preview_diff(self, project_root: Path, proposal: ChangeProposal) -> str:
        tx = ChangeTransaction(project_root)
        return tx.preview(proposal.changes)

    def apply(self, project_root: Path, proposal: ChangeProposal) -> str:
        tx = ChangeTransaction(project_root)
        return tx.apply(proposal.changes, proposal.summary)

    def rollback(self, project_root: Path, tx_id: str):
        ChangeTransaction(project_root).rollback(tx_id)
