# Roadmap — para considerar o Fábrica App "terminado"

Definição de pronto: tudo que aparece na tela é real, a interface não congela,
funciona com Ollama no Ubuntu e toda alteração feita pela IA é reversível.

Legenda: [x] feito · [ ] pendente · [?] depende de decisão

## Etapa 0 — Base
- [x] `.gitignore` para estado de execução, caches e builds
- [x] `AGENTS.md` com regras do projeto
- [x] Este roadmap; changelogs antigos e prompts do Codex movidos para `docs/archive/`

## Etapa 1 — Honestidade e correções rápidas
- [ ] Remover dados falsos da UI (score 84/100, "PASS" fixos, atividade recente, barra de status)
- [ ] Card Conclusão ligado ao resultado real dos gates
- [ ] Corrigir `\\n` literal em mensagens; unificar versão; remover código morto
- [ ] Esconder/remover botões sem ação (sidebar, Tema, Ajuda)

## Etapa 2 — Interface responsiva
- [ ] Chamadas de IA em thread, com cancelamento
- [ ] Health-check da IA assíncrono e menos frequente

## Etapa 3 — Qualidade da IA local
- [ ] Enviar `num_ctx` (política `context_window`) ao Ollama; aumentar `max_tokens` do agente
- [ ] Avisar quando o contexto do projeto for truncado
- [ ] Re-tentativa quando a IA devolver JSON inválido

## Etapa 4 — Linux [?]
- [ ] Configs/logs em diretórios de usuário (XDG)
- [ ] Gates usam o Python/venv do projeto, não `sys.executable`
- [ ] Bloqueio de rede real nos gates (quando disponível)
- [?] Destino do código específico de Windows (.bat, Inno Setup, Job Objects)

## Etapa 5 — Checkpoints restauráveis
- [ ] Checkpoint com conteúdo dos arquivos e botão "Restaurar" no Histórico

## Etapa 6 — Ciclo autônomo [?]
- [?] "Corrigir até ficar verde": gates → IA → proposta → gates, com limite de iterações

## Etapa 7 — Limpeza estrutural
- [ ] Dividir `main_window.py`; consolidar módulos duplicados (benchmark, advisors)
- [ ] Unificar testes `_v06`/`_v09`/`_v18`
- [ ] Empacotamento para Ubuntu (script `fabrica` + `.desktop`)

## Final
- [ ] README com instalação, uso e estado do projeto
