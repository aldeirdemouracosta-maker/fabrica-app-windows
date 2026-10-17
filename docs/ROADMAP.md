# Roadmap — para considerar o Fábrica App "terminado"

Definição de pronto: tudo que aparece na tela é real, a interface não congela,
funciona com Ollama no Ubuntu e toda alteração feita pela IA é reversível.

Legenda: [x] feito · [ ] pendente · [?] depende de decisão

## Etapa 0 — Base
- [x] `.gitignore` para estado de execução, caches e builds
- [x] `AGENTS.md` com regras do projeto
- [x] Este roadmap; changelogs antigos e prompts do Codex movidos para `docs/archive/`

## Etapa 1 — Honestidade e correções rápidas
- [x] Remover dados falsos da UI (score 84/100, "PASS" fixos, atividade recente, barra de status)
- [x] Card Conclusão ligado ao resultado real dos gates
- [x] Corrigir `\\n` literal em mensagens; unificar versão; remover código morto
- [x] Esconder/remover botões sem ação (sidebar, Tema, Ajuda)

## Objetivo (decidido em 2026-10-06)
Transformar o Fábrica num agente de programação **tipo Codex / Claude Code com IA local**.
- Backend padrão: **llama.cpp (`llama-server`, build Vulkan)**; demais servidores
  compatíveis com OpenAI (KoboldCpp, Jan, llamafile, LocalAI, MLC, mistral.rs, Ollama)
  entram como perfis prontos.
- O ciclo do agente é construído no próprio Fábrica (não usa Aider/OpenHands),
  reaproveitando transação/rollback, sandbox e gates.

## Etapa 2 — Interface responsiva
- [x] Chamadas de IA fora da thread da interface, com cancelamento
- [x] Verificação de saúde da IA assíncrona e menos frequente
- [x] Confirmação de API externa funcionando a partir de thread de fundo

## Etapa 3 — llama.cpp como padrão e respostas confiáveis
- [x] Perfis prontos: llama.cpp (padrão), KoboldCpp, Jan, llamafile, LocalAI, MLC, mistral.rs, Ollama, personalizado
- [x] Ler o contexto real do servidor (`/props` no llama.cpp; `num_ctx` no Ollama) e limitar o contexto do projeto
- [x] Limite de resposta adequado para o agente; aviso de contexto truncado
- [x] Saída estruturada (JSON schema) quando o servidor suportar; nova tentativa se vier inválida

## Etapa 4 — Linux
- [x] Configs/logs em diretórios de usuário (XDG)
- [x] Gates usam o Python/venv do projeto, não `sys.executable`
- [x] Bloqueio de rede real nos gates quando disponível
- [x] Código específico de Windows isolado em `packaging/windows/`

## Etapa 5 — Checkpoints restauráveis
- [x] Checkpoint com conteúdo e botão "Restaurar" no Histórico
- [x] Checkpoint automático antes de aplicar alterações da IA (a sessão do agente da Etapa 6 usa o mesmo mecanismo)

## Etapa 6 — Agente com ferramentas (núcleo "tipo Codex")
- [x] Protocolo de ferramentas: listar/ler/buscar arquivos, editar trecho, rodar gates
- [x] Ciclo planejar → agir → observar, com limite de passos e cancelamento
- [x] Edições ficam pendentes até aprovação (diff), com rollback da sessão
- [x] Painel mostrando cada passo do agente em tempo real
- [x] Modo "corrigir até ficar verde" usando os gates

## Etapa 7 — Revisão e limpeza (revisada em 2026-10-07)
- [x] Erros da revisão: E2 contexto memorizado errado; E3 Ollama antigo sem schema;
      E4 checkpoints lentos; E5 restaurar arquivo↔pasta; E6 endereço errado no erro
- [x] E1 + enxugar interface: barra com 3 botões + menu "☰ Mais"; banner compacto;
      remover "Hardware IA", "Gerar interface" e pastas vazias; juntar Privacidade;
      "Corrigir erros" e IA do editor passam a usar o agente
- [x] Dividir `main_window.py` (layout + mixins em app/ui/*_actions.py)
- [x] Benchmark adaptado ao llama.cpp; unificar testes `_v06`/`_v09`/`_v18`
- [x] Empacotamento para Ubuntu (`packaging/linux/install.sh`: comando `fabrica` + `.desktop`)

## Etapa 8 — Busca de melhorias (botão "Atualização")
- [x] Atualizações do próprio Fábrica via git (fetch, log, atualizar com checkpoint)
- [x] Dependências do projeto: versões novas (PyPI, npm…) e falhas de segurança (OSV.dev)
- [x] Repositórios acompanhados (qualquer git; llama.cpp na lista inicial)
- [x] Verificação diária automática respeitando o modo de privacidade; contador no botão
- [x] Resumo pela IA local e "Atualizar com o agente"

## Depois
- [x] Respostas em streaming (chat, análise, explicação; progresso do agente) com cancelamento real
- [x] Busca de projetos parecidos (GitHub/GitLab/Codeberg), aba em Atualização

## Etapa 11 — Agente para modelos pequenos e ideias do Aether (2026-10-17)
- [x] Edição tolerante, leitura por trechos, busca com ripgrep, instruções do projeto
- [x] Checagem rápida após editar (compile/JSON/Ruff)
- [x] Mapa do código (tree-sitter offline, com alternativas sem dependência)
- [x] `!comandos` + `/enviar`, verificação que vence, sessões do agente, diagnóstico rápido
- [x] Commit git opcional após aplicar o DIFF
- [ ] Modo arquiteto (um modelo planeja, outro edita) — avaliar após teste com modelo real

## Final
- [x] README com instalação, uso e estado do projeto
