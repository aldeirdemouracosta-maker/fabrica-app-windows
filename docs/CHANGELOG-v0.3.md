# FÁBRICA - APP v0.3 — Agente de Engenharia

## Implementado
- Context Builder local com limite de contexto.
- Análise de projeto via Ollama.
- Proposta estruturada de alterações em JSON.
- Preview de DIFF sem modificar arquivos.
- Aprovação manual antes de escrita.
- Transação com backup por arquivo.
- Rollback da última transação da sessão.
- Bloqueio de path traversal.
- Proteção da pasta `.fabrica`.
- Botões Aplicar DIFF, Rejeitar DIFF e Rollback.

## Fluxo
1. Abrir/importar projeto.
2. Analisar.
3. Pedir correção.
4. IA produz proposta.
5. Usuário revisa DIFF.
6. Aplicar ou rejeitar.
7. Rollback disponível após aplicação.

## Limitação proposital
A IA ainda não executa comandos nem testes automaticamente. Isso entra na próxima fase,
com gates assíncronos e allowlist de comandos.
