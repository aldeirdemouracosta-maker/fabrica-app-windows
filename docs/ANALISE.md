# Análise da versão 2.0.3 e o que mudou na 3.0

## Diagnóstico da 2.0.3

A 2.0.3 tinha bastante infraestrutura: cerca de 7.300 linhas e 106 testes, todos passando.
O que faz um app ser um "Codex", porém, estava incompleto:

| Ponto | Situação na 2.0.3 | Efeito |
|---|---|---|
| Agente | Uma única chamada: envia até 60 mil caracteres de arquivos e pede à IA um JSON com os arquivos **inteiros** reescritos. | Não investiga, não roda testes, não corrige o próprio erro. Não é um agente. |
| Limite de resposta | `max_tokens` padrão de **1024**. | Arquivos médios ou grandes não cabem; o "Corrigir erros" tende a falhar com JSON cortado. |
| Interface | Chamadas de IA feitas na thread da janela. | A janela congela durante a resposta da IA. |
| API na nuvem | Só pelo formato "compatível com OpenAI", sem ferramentas nem streaming. | Não usa os recursos de agente dos provedores. |
| Custo | Estimado por "caracteres ÷ 4". | O gasto mostrado não é o real. |
| Painel "Atividade recente" | Texto fixo ("✓ Testes executados", "✖ Erro em ui/main.py"). | Mostra informação falsa ao usuário. |
| Escopo | Benchmark de hardware, gráficos de tokens/s, detecção de regressão, pacote de suporte, validação de Windows. | Muito código fora do objetivo principal. |
| Build | Scripts `.bat`/`.ps1` para rodar à mão no Windows. | Não havia build automático nem instalador gerado na nuvem. |

## O que foi mantido (reescrito de forma enxuta)

- Confinamento de caminhos ao projeto e proibição de mexer em `.fabrica`.
- Backup antes de alterar e Rollback. Agora cada **execução inteira** do agente vira uma
  entrada no histórico, e qualquer uma pode ser desfeita.
- Máscara de segredos antes de enviar à nuvem, com mais padrões: chaves `sk-ant-`,
  `github_pat_`, Slack, senhas em `.env`/JSON/YAML.
- Chave de API no cofre do Windows (`keyring`).
- Suporte a modelo local (Ollama/LM Studio) e limite de gasto diário.
- Escrita atômica das configurações.

## O que é novo na 3.0

1. **Agente de verdade**, em ciclo com ferramentas:
   - ferramentas: `list_dir`, `read_file`, `search`, `write_file`, `edit_file` (troca de
     trecho, preservando as quebras de linha do Windows) e `run_command` (PowerShell, com
     limite de 5 minutos, cancelável, encerrando a árvore de processos);
   - o mesmo ciclo funciona com o Claude e com modelos locais.
2. **Claude nativo**, pelo SDK oficial `anthropic`:
   - respostas em tempo real;
   - cache de prompt, que reduz o custo das etapas seguintes;
   - esforço `high`;
   - troca automática de modelo se um pedido for recusado (`fallbacks`);
   - repetição automática quando a API está ocupada;
   - tokens e custo reais.
3. **Janela que não trava**: o agente roda em segundo plano, com botão **Parar**.
4. **Permissões**: pergunta antes de editar ou rodar comandos, mostrando o conteúdo. O
   **Modo automático** faz tudo sem perguntar.
5. **`AGENTS.md`**: instruções por projeto, como no Codex e no Claude Code.
6. **Build automático** (GitHub Actions):
   - testes no Windows e no Linux;
   - `.exe` com PyInstaller e verificação de que ele abre;
   - instalador em português (Inno Setup) sem exigir administrador;
   - publicação em Releases ao criar uma tag.

## Versão 3.0 — segunda rodada

- Interface refeita no layout do mockup: cabeçalho com status e CPU/RAM/GPU, menu lateral, banner,
  cartões Projeto/Conclusão/Execução Segura/Gates, explorador, abas Terminal/Problemas/Gates/Diff/Build,
  painel do assistente e atividade recente. Os valores são reais, diferente dos números fixos da 2.0.3.
- Importar ZIP com segurança e exportar o projeto em ZIP.
- Gates reais por tipo de projeto, lista de problemas clicável, diff de cada tarefa, editor de código.
- Mais parecido com o Codex: plano visível (checklist), modos Somente leitura / Perguntar antes /
  Automático, e revisão por diff.
- Ícone do aplicativo e do instalador.
- Removido: "Visual Lab" do mockup, porque não teria função real por trás.

## Versão 3.1 — trabalho contínuo

- Estado do projeto salvo em `.fabrica/estado.json` (conversa, plano, fila, atividades), com
  salvamento automático e botões Salvar / Retomar projeto. Tarefa interrompida volta para a fila.
- Página Agente IA em tela cheia, com fila de tarefas processada em ordem.
- Pendências (arquivos ausentes, TODOs, gates que falharam, itens da Conclusão) com "Resolver".
- Atualizar Build: dependências x versão mais recente, vulnerabilidades (OSV.dev) e busca de peças
  em forjas por perfil de uso (Global, Eurásia, FOSS, Self-hosted).
- Análise de Segurança por severidade; Sugestões e revisões rodam em modo somente leitura.
- Baixar o app construído em ZIP.
- Modelos locais pequenos que escrevem a chamada de ferramenta como texto JSON passam a funcionar.

## Versão 3.2 — Git, GitHub e mockups

- Git e GitHub integrados (commit automático por tarefa, histórico, reverter, branches, push/pull,
  publicar, clonar, pull request, builds do Actions). O token vai só como cabeçalho, nunca na URL.
- Estúdio de mockups: gerar mockup HTML por descrição ou imagem, implementar, comparar, revisar
  usabilidade; imagens anexadas vão ao modelo (Claude, Gemini, Ollama com visão).
- Assinatura digital opcional do executável e do instalador no build.
- Janela cabe em telas menores: páginas, menu e assistente rolam quando falta espaço.

## Versão 3.3 — Ada e o novo layout (mockup 2 + extras do mockup 1)

Do pacote de melhorias (escrito para Delphi, reescrito em Python):
- aproveitado: menu enxuto com grupo "Mais", Início limpo sem projeto, máquina de estados
  (início → parado → confirmando → executando → resultado, em `core/appstate.py`), feedback
  padronizado com até 3 próximos passos, ação "Executar testes";
- adaptado: a confirmação "Deseja continuar?" vale só no modo Perguntar antes, e o Sim aprova a
  tarefa inteira; o prompt não diz "IA local", porque o app também usa nuvem;
- descartado: status inventados ("Sandbox ALL OK", "Acessibilidade OK"), botão Team e janela sem a
  barra do Windows.

Novidades: assistente Ada (nome configurável), próximos passos clicáveis, cartão de Gates com a
falha em destaque, Novo/Fechar projeto, servidor llama.cpp (Vulkan/CUDA/CPU) nas opções locais.

## Versão 3.4 — modo terminal (estilo Codex) e licença

- Comando `fabrica` para Linux (e qualquer sistema com Python): conversa no terminal com indicador
  de progresso, saída dos comandos, trecho editado, plano, resumo com tempo/etapas/tokens e próximos
  passos numerados; `fabrica exec` para scripts (com `--json`). IA local por padrão.
- Núcleo compartilhado com o app de janela (`agent/factory.py`, `agent/describe.py`); no Linux os
  comandos rodam no bash; chaves com alternativa a cofre (variáveis de ambiente / arquivo 600).
- Comandos do agente sem `.pyc` (corrige o caso raro de o Python rodar a versão antiga de um
  arquivo editado no mesmo segundo do último teste).
- Licença proprietária (EULA) no instalador e avisos de terceiros gerados no build.

## Versão 3.5 — terminal mais robusto com modelos locais pequenos

Comparação com Claude Code, Codex CLI, OpenCode, Aider, Goose e agentes locais em Python
(local-cli, local-claude-code). Foram aproveitadas só ideias, sem copiar código:

- Nome de ferramenta e de campo tolerantes (`bash`, `Read`, `str_replace`, `file_path`, `cmd`...) e
  JSON quase certo consertado (vírgula sobrando, aspas simples, chave faltando, `<tool_call>` do Qwen).
- Ação repetida: na 3ª chamada idêntica a ação é barrada e a IA é avisada; após 3 bloqueios a tarefa
  para. Gravar ou editar um arquivo zera a contagem (reler e testar de novo continuam valendo).
- Ferramenta `glob` (achar arquivos por padrão, com `**`).
- `/compactar` e resumo automático quando a conversa passa de 80% do contexto; `/contexto [tokens]`.
- `@arquivo` no pedido anexa o arquivo; Tab completa comandos, argumentos de `/ia` e `/modo` e caminhos.
- O tamanho do contexto do Ollama não muda pela API compatível com OpenAI (vem de
  `OLLAMA_CONTEXT_LENGTH`), por isso o "contexto adaptativo" virou o resumo automático.

## Versão 3.6 — perguntas, modo plano e contexto também na janela

- Ferramenta `ask_user`: a assistente pergunta no meio da tarefa (opções numeradas no terminal,
  caixa de diálogo na janela); sem resposta (ou em `fabrica exec`) ela segue pela opção mais segura.
- `/plano <pedido>` no terminal: só leitura, plano numerado e "Executar este plano?" antes de mudar
  algo. (Na janela, o modo "Perguntar antes" já faz a assistente mostrar o plano e pedir "Deseja
  continuar?".)
- O resumo da conversa agora fica no próprio agente (`Agent.compact`), usado pelo terminal e pela
  janela: acima de 80% do contexto a conversa é resumida antes do próximo pedido.
- `@arquivo` também no chat da janela (módulo comum `agent/mentions.py`).

## Próximos passos sugeridos

- Terminal: `web_fetch`; depois subagentes, MCP, ganchos e comandos personalizados (4.0).

- Tema claro (botão Tema do mockup 2).
- Sandbox isolado de verdade (Windows Sandbox, só no Windows Pro) antes de mostrar "Sandbox OK".
- Pré-visualização do mockup HTML dentro do app (hoje abre no navegador, para o instalador não
  crescer ~150 MB com o navegador embutido).
- Aprovar ou recusar trechos individuais do diff (hoje a revisão é por tarefa inteira).
- Busca de dependências também em pyproject.toml, Cargo.toml, go.mod e .csproj.
