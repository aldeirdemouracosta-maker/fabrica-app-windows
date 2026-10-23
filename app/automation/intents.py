"""Pedidos em linguagem natural no chat viram ações (sem procurar botão).

Regras simples e previsíveis (não gastam chamada de IA): comandos curtos como
"roda os testes" ou "desfaz" são ações; frases no imperativo que pedem mudança
no código ("adicione…", "corrija…") viram um objetivo para o agente; o resto é
conversa.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


@dataclass
class Intent:
    kind: str          # run_tests | undo | apply | reject | analyze | init | fix_tests | queue | objective | chat
    text: str = ""


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c)).strip()


ACTIONS = [
    # "corrija os testes", "faça os testes passarem", "conserta os gates"
    ("fix_tests", r"^(corrij\w*|corrig\w*|conserte|consert\w*|arrum\w*|faca|faz)\b(\s+\w+){0,3}\s+(os\s+)?(testes|gates)\b"),
    ("run_tests", r"^(roda|rode|rodar|executa|execute|executar|testa|testar|verifica|verifique)\b.*\b(testes?|gates?|projeto)\b"),
    ("undo", r"^(desfaz|desfaca|desfazer|volta|voltar|reverte|reverter|rollback)\b"),
    ("apply", r"^(aplica|aplique|aplicar|aceita|aceite|aceitar|pode aplicar)\b"),
    ("reject", r"^(rejeita|rejeite|rejeitar|descarta|descarte|descartar)\b"),
    ("analyze", r"^(analisa|analise|analisar|avalia|avalie|revisa|revise)\b.*\b(projeto|codigo)\b"),
    ("init", r"^(gera|gere|gerar|cria|crie|criar|atualiza|atualize)\b.*\bagents(\.md)?\b"),
]
OBJECTIVE_VERBS = (
    "adicion", "acrescent", "cri", "implement", "corrij", "corrig", "consert", "arrum",
    "refator", "remov", "apag", "alter", "mud", "troqu", "troc", "renomei", "renome",
    "escrev", "faca", "faz", "melhor", "otimiz", "atualiz", "inclu", "separ", "extrai",
    "document", "traduz", "migr", "configur", "integr", "valid",
)


def detect_intent(text: str) -> Intent:
    raw = (text or "").strip()
    plain = _plain(raw)
    if not plain or plain.endswith("?"):
        return Intent("chat", raw)
    for kind, pattern in ACTIONS:
        if re.search(pattern, plain):
            return Intent(kind, raw)
    first = re.split(r"[\s,:;]+", plain, maxsplit=1)[0]
    if len(plain.split()) >= 3 and first.startswith(OBJECTIVE_VERBS):
        return Intent("objective", raw)
    return Intent("chat", raw)
