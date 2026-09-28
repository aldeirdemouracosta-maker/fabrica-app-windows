# FÁBRICA - APP v0.6 — Windows Job Objects + Cancelamento + Release

## Implementado
- suporte a Windows Job Objects via `ctypes`;
- `KILL_ON_JOB_CLOSE`;
- limite de memória por processo configurável (Windows);
- cancelamento manual de gates em execução;
- SandboxRunner persistente durante cada gate;
- encerramento por Job Object quando disponível;
- fallback por árvore de processos com `psutil`;
- painel Sandbox mostra capacidades reais da plataforma;
- criação de ZIP portátil de release;
- manifesto JSON + SHA-256 do artefato.

## Política atual
- Rede continua **não bloqueada** no nível do SO.
- AppContainer e Windows Sandbox ainda não estão ativos.
- Job Objects são usados apenas no Windows.
- Em Linux/macOS durante desenvolvimento, o fallback continua funcional.

## Próxima fase sugerida
v0.7:
- Editor de Código real;
- abrir arquivo pelo Explorer;
- syntax highlighting;
- busca;
- salvar com checkpoint;
- integração direta Editor ↔ Agente IA ↔ DIFF.
