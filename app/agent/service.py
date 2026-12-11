
from __future__ import annotations
from pathlib import Path
import re
import inspect

from app.agent.context_builder import ContextBuilder
from app.agent.proposal import parse_proposal, ChangeProposal, ProposalError, PROPOSAL_SCHEMA
from app.agent.safety import ProposalPolicy, ProposalBlocked, verify_proposal, feedback_for, sha256_file, resolve_in_root, normalize_rel
from app.agent.transaction import ChangeTransaction
from app.memory.store import ProjectMemory
from app.skills.library import SkillLibrary

# Estimativa conservadora para código: ~3 caracteres por token.
CHARS_PER_TOKEN = 3
DEFAULT_CONTEXT_CHARS = 60000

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
- não execute comandos e não sugira comandos para serem executados;
- altere SOMENTE os arquivos permitidos (quando houver lista) e nunca arquivos de teste;
- cada "content" é o arquivo INTEIRO, em código válido — nunca uma frase ou descrição;
- não afirme que testes passaram se não recebeu resultado real.
"""


class EngineeringAgent:
    def __init__(self, ai_client, external_coordinator=None, skills: SkillLibrary | None = None,
                 use_memory: bool = False, policy: ProposalPolicy | None = None):
        self.ai = ai_client
        self.policy = policy or ProposalPolicy()
        self.external_coordinator = external_coordinator
        self.context_builder = ContextBuilder()
        self.last_context_note = ""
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

    def _chat(self, prompt: str, task: str, on_token=None, schema=None) -> str:
        target = self.external_coordinator or self.ai
        kwargs = {}
        if on_token is not None:
            kwargs["on_token"] = on_token
        if schema is not None and _accepts(target.chat, "schema"):
            kwargs["schema"] = schema
        return target.chat(prompt, task=task, **kwargs)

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
        self._note_context(limit)
        return context

    def _note_context(self, limit: int) -> None:
        cb = self.context_builder
        if cb.last_skipped or cb.last_cut_files:
            self.last_context_note = (
                f"Contexto limitado a ~{limit // 1000}k caracteres pela janela do modelo: "
                f"{cb.last_included} arquivo(s) enviados, {cb.last_skipped} deixado(s) de fora, "
                f"{cb.last_cut_files} cortado(s)."
            )
        else:
            self.last_context_note = ""

    def analyze(self, project_root: Path, request: str = "Analise o projeto e aponte riscos e próximos passos.",
                on_token=None) -> str:
        header = (
            "Você é um engenheiro de software local-first.\n\n"
            f"PEDIDO:\n{request}\n\n"
            f"{self._extra_context(project_root, request)}"
        )
        footer = "\n\nResponda de forma objetiva com achados, riscos e próximos passos."
        context = self._build_context(project_root, request, "analysis", header + footer)
        prompt = header + f"CONTEXTO DO PROJETO:\n{context}" + footer
        return self._chat(prompt, "analysis", on_token=on_token)

    def propose(self, project_root: Path, request: str, task: str = "fix", on_token=None,
                policy: ProposalPolicy | None = None) -> ChangeProposal:
        """Pede a proposta ao modelo e a verifica (escopo, sintaxe, testes na cópia).

        Resposta que não vira proposta estrita (mesmo após uma nova tentativa) levanta
        ProposalError. Escopo/sintaxe/testes ficam em ``proposal.report``; só aplica
        quem tem ``report.can_apply``.
        """
        policy = policy or self.policy
        scope = ""
        if policy.allowed_files:
            scope = ("\n\nARQUIVOS PERMITIDOS (altere somente estes, nenhum outro):\n"
                     + "\n".join(f"- {f}" for f in policy.allowed_files))
        head = (
            SYSTEM_INSTRUCTION
            + "\n\nPEDIDO DO USUÁRIO:\n" + request + scope + guidance_for(request)
            + self._extra_context(project_root, request)
            + "\n\nCONTEXTO DO PROJETO:\n"
        )
        limit = self._context_chars(task, head)
        context = self.context_builder.build(project_root, request, max_total_chars=limit,
                                             only=policy.allowed_files)
        self._note_context(limit)
        prompt = head + context
        proposal = self._request_proposal(prompt, task, on_token)
        proposal.report = verify_proposal(project_root, proposal, policy)
        history = [f"tentativa 1: {proposal.report.state}"]
        # Uma única rodada com o resultado real da verificação (nunca mais que isso).
        rounds = max(0, min(policy.feedback_rounds, 1))
        feedback = feedback_for(proposal.report) if rounds and not proposal.report.can_apply else ""
        if feedback:
            retry_prompt = (
                prompt + "\n\nSUA PROPOSTA ANTERIOR (arquivos completos):\n" + _render_changes(proposal)
                + "\n\nRESULTADO REAL DA VERIFICAÇÃO (feito pelo Fábrica numa cópia):\n" + feedback
                + "\n\nCorrija as CAUSAS no(s) arquivo(s) permitido(s) — sem tabelas de casos especiais "
                  "para os exemplos — e responda de novo SOMENTE com o JSON no formato pedido.")
            try:
                second = self._request_proposal(retry_prompt, task, on_token)
            except ProposalError as exc:
                history.append(f"tentativa 2: resposta inválida ({exc})")
            else:
                second.report = verify_proposal(project_root, second, policy)
                history.append(f"tentativa 2 (com o resultado da verificação): {second.report.state}")
                proposal = second
        proposal.report.attempts = history
        if proposal.report.can_apply:
            self._remember(project_root, "decision", f"Proposta para '{request[:120]}': {proposal.summary}")
        return proposal

    def _request_proposal(self, prompt: str, task: str, on_token) -> ChangeProposal:
        """Pede ao modelo; no máximo UMA nova tentativa se a resposta não for uma proposta estrita."""
        raw = self._chat(prompt, task, on_token=on_token, schema=PROPOSAL_SCHEMA)
        try:
            return parse_proposal(raw)
        except ProposalError as first:
            retry = (prompt + f"\n\nSUA RESPOSTA ANTERIOR FOI REJEITADA: {first}\n"
                     "Responda de novo SOMENTE com o JSON no formato pedido.")
            raw = self._chat(retry, task, on_token=on_token, schema=PROPOSAL_SCHEMA)
            try:
                return parse_proposal(raw)
            except ProposalError as second:
                raise ProposalError(
                    f"Proposta inválida após 2 tentativas ({second}). Nada foi alterado.") from second

    def preview_diff(self, project_root: Path, proposal: ChangeProposal) -> str:
        tx = ChangeTransaction(project_root)
        return tx.preview(proposal.changes)

    def check_releasable(self, project_root: Path, proposal: ChangeProposal) -> None:
        """Levanta ProposalBlocked se a proposta não pode ser aplicada agora."""
        report = getattr(proposal, "report", None)
        if report is None:
            return  # proposta montada à mão (sem verificação); a confirmação humana continua
        if not report.can_apply:
            raise ProposalBlocked(f"Proposta bloqueada — {report.state}.\n{report.describe()}")
        from app.agent.safety import proposal_digest
        if proposal_digest(proposal) != report.proposal_digest:
            raise ProposalBlocked("A proposta mudou depois da verificação. Gere e verifique de novo.")
        root = Path(project_root).resolve()
        for rel, digest in report.original_hashes.items():
            if sha256_file(resolve_in_root(root, rel)) != digest:
                raise ProposalBlocked(
                    f"{rel} mudou desde a revisão. Gere uma nova proposta; nada foi alterado.")

    def apply(self, project_root: Path, proposal: ChangeProposal) -> str:
        self.check_releasable(project_root, proposal)
        tx = ChangeTransaction(project_root)
        return tx.apply(proposal.changes, proposal.summary)

    def rollback(self, project_root: Path, tx_id: str):
        ChangeTransaction(project_root).rollback(tx_id)


_MONEY_WORDS = re.compile(
    r"centavo|dinheiro|pre[çc]o|cobran[çc]a|moeda|arredond|desconto|estorno|reembolso|"
    r"money|price|currency|rounding|refund|discount|cents", re.I)

DECIMAL_GUIDANCE = (
    "\n\nORIENTAÇÃO PARA VALORES EM DINHEIRO E ARREDONDAMENTO:\n"
    "- Não use float para dinheiro: 1.1 * 100 vira 110.00000000000001.\n"
    "- Use decimal.Decimal construído a partir de TEXTO (Decimal(str(valor))) e arredonde com "
    "quantize(Decimal(1), rounding=ROUND_HALF_UP) (\"meio centavo para cima\").\n"
    "- Não use math.ceil nem round(): ceil sobe sempre (1.10 viraria 1.11) e round() arredonda "
    "metade para o par.\n"
    "- Mantenha as assinaturas e devolva int quando a função promete centavos inteiros.\n")


def guidance_for(request: str) -> str:
    """Orientação genérica, só quando o pedido trata de dinheiro/arredondamento."""
    return DECIMAL_GUIDANCE if _MONEY_WORDS.search(request or "") else ""


def _render_changes(proposal: ChangeProposal, limit: int = 24000) -> str:
    text = "".join(f"\n===== FILE: {c.path} =====\n{c.content}\n" for c in proposal.changes)
    return text if len(text) <= limit else text[:limit] + "\n[... cortado ...]\n"


def _accepts(fn, name: str) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
