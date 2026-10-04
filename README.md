# Fábrica App 3.4 — agente de programação para Windows 10 e 11

Você descreve a tarefa em português. O agente lê o projeto, edita arquivos, roda testes
e comandos e corrige o que falhar, até terminar. É a mesma ideia do Codex e do Claude Code,
numa janela simples em português.

## Tela

A interface segue o mockup aprovado (`docs/mockup_reference.png`):
- **no topo**: status da IA, uso de CPU, RAM e GPU (a GPU só aparece em placas NVIDIA);
- **à esquerda**: o menu enxuto (Início, Projeto, IA, Mockups e UI, Build, Testes, Git e GitHub,
  Pendências) e o grupo **Mais** (Conclusão, Segurança, Execução Segura, Alterações, Editor,
  Sistema, Configuração);
- **Início**: sem projeto, só as boas-vindas com **Importar ZIP / Abrir / Novo projeto** e os
  recentes; com projeto, o explorador, as abas **DIFF** / Terminal / Problemas / Saída / Build /
  Atividade e os cartões Conclusão, Execução segura e Gates (a falha aparece em destaque, com
  "Corrigir com a assistente");
- **à direita**: o assistente, com ações rápidas, plano da tarefa e atividade recente;
- **embaixo**: o explorador de arquivos e as abas Terminal, Problemas, Gates, Diff e Build.

Todos os números mostrados (pontuação de Conclusão, PASS dos Gates) vêm de verificações
reais do seu projeto; nenhum resultado é inventado.

## O que ele faz

- **Trabalha sozinho, em ciclo**: investiga → altera → roda os testes → corrige → resume.
  Em tarefas maiores, mostra o **plano** como checklist e vai marcando os passos concluídos.
- **Importa projetos em ZIP**, com proteção contra ZIP malicioso (Zip Slip, arquivos gigantes),
  e **exporta** o projeto em ZIP sem `.git`, `node_modules` e ambientes virtuais.
- **Gates e testes reais**: compila, roda os testes (pytest, npm, .NET, Rust, Go, Maven/Gradle) e
  procura senhas expostas. Os erros viram uma lista clicável que abre o arquivo na linha certa.
- **Três modos de permissão**, como no Codex: *Somente leitura*, *Perguntar antes* e
  *Automático no projeto*.
- **Ada, a assistente** (nome editável em Configurações): responde no formato "✓ concluído +
  resultado real + próximos passos", e os **próximos passos viram botões**. No modo *Perguntar
  antes*, ela mostra o plano e pergunta "Deseja continuar?"; um clique em **Sim, continuar** aprova
  as ações daquela tarefa (em vez de uma janela de permissão por arquivo). A ação **Testar** roda os
  testes de verdade e ela conta o resultado na conversa.
- **Salvar e retomar o projeto**: conversa, plano e **fila de tarefas** ficam em
  `.fabrica/estado.json` dentro do projeto. O estado é salvo sozinho ao fim de cada tarefa e ao
  fechar o app; ao reabrir o projeto (mesmo depois de desligar o PC) tudo volta, e o botão
  **▶ Retomar projeto** continua a fila pendente ou a conversa de onde parou. Uma tarefa que estava
  rodando quando o PC desligou volta para a fila.
- **Agente IA em tela cheia**: chat grande, caixa de mensagem maior, fila de tarefas que roda em
  ordem (subir, descer, refazer, remover) e **💡 Sugestões** de ajustes e novas construções.
- **Pendências**: arquivos referenciados que não existem, TODO/FIXME, verificações que falharam e
  itens da Conclusão, cada um com **Resolver com o agente** ou **mandar para a fila**.
- **Atualizar Build**: versão de cada dependência x a mais recente (PyPI, npm), vulnerabilidades
  conhecidas (OSV.dev) e busca de **peças** (componentes open source) por perfil de uso:
  Global/Enterprise (GitHub, GitLab, Bitbucket, Azure Repos), Eurásia/Soberania (Gitee, GitVerse,
  Dooray!), Comunidade/FOSS (Codeberg, Forgejo, Sourcehut) e Self-hosted/Leve (Gitea, Forgejo,
  OneDev, Gogs — informe o endereço do seu servidor). Onde não há API pública, vira link de busca.
- **Análise de Segurança**: segredos expostos, código arriscado (eval, shell=True, SQL montado com
  texto, innerHTML...) e dependências vulneráveis, por severidade, com revisão e correção pelo agente.
- **Git e GitHub integrados**: iniciar o Git no projeto, ver o que mudou, commit (e **commit automático
  a cada tarefa da IA**, só com os arquivos que ela alterou), histórico com o diff de cada versão,
  **reverter** um commit, branches, enviar (push) e atualizar (pull). Com um token do GitHub (fica no
  cofre do Windows): **publicar** o projeto num repositório novo, **clonar** um dos seus repositórios,
  abrir **pull request** e acompanhar os **builds do GitHub Actions**. Precisa do Git para Windows
  (`winget install --id Git.Git -e`).
- **Mockups e UI**: importe imagens de mockup (prints, fotos de rascunho, telas de outros apps) ou
  descreva a tela; a IA gera um **mockup HTML navegável** (abre no navegador, sem internet) em vários
  estilos (escuro neon, claro, corporativo, Fluent do Windows 11, Material...), **implementa** o mockup
  no projeto, **compara** com o app atual e revisa **usabilidade e acessibilidade**. No Agente IA dá
  para **anexar imagens** a qualquer mensagem. Para a IA enxergar imagens, use um modelo com visão
  (Claude, Gemini, ou local gemma3/gemma4, qwen2.5vl, llava).
- **Baixar app (ZIP)**: compacta a pasta do app construído (`dist/`, `build/`, `release/`...) ou,
  se ainda não houver build, o código-fonte.
- **Três opções de IA**:
  - **Claude na nuvem**: o mais capaz, pago por uso. Precisa de uma chave de API.
  - **Outra API na nuvem**: Google Gemini (tem plano gratuito), OpenAI, OpenRouter ou Groq.
  - **Modelo local** (Ollama, LM Studio ou **llama.cpp**): grátis e sem internet. Nada sai do seu
    PC. Com o llama.cpp, rode `llama-server -m modelo.gguf --jinja -ngl 99 --port 8080`; o build
    **Vulkan** acelera placas AMD e Intel.
- **Segurança**:
  - por padrão, pede sua permissão antes de salvar arquivos ou rodar comandos;
  - cada tarefa pode ser revista (diff) e desfeita inteira em **Alterações**;
  - o agente não sai da pasta do projeto;
  - senhas e chaves encontradas nos arquivos são mascaradas antes de ir para a nuvem;
  - a sua chave de API fica no Gerenciador de Credenciais do Windows, nunca num arquivo.
- **Controle de gasto**: o gasto do dia aparece na barra inferior, calculado com os tokens
  reais informados pela API, e você pode definir um limite diário.
- **Instruções por projeto**: se a pasta tiver um `AGENTS.md` (ou `FABRICA.md`), o agente
  segue as regras escritas nele.

## Modo terminal (Linux) — estilo Codex, com IA local

O mesmo motor também roda **só no terminal**, sem interface gráfica, com a **IA local como padrão**
(na primeira vez ele procura Ollama, llama.cpp ou LM Studio rodando no computador).

```
$ cd meu-projeto
$ fabrica
╭───────────────────────────────────────────────╮
│ ✦ Fábrica App — terminal 3.6.0                 │
│ IA: Ollama • qwen2.5-coder:7b (local)  ● online │
╰───────────────────────────────────────────────╯
› corrija os testes que estão falhando
☰ Plano (0/2)
• Rodando python3 -m pytest -q
  └ ✖ código 1
• Editando src/app.py
  -     return a - b
  +     return a + b
• Rodando python3 -m pytest -q
  └ ✔ ok (código 0)
Ada › ✓ Correção concluída. Testes 1/1 PASS.
── Trabalhou 12s • 5 etapa(s) • 750 tokens ──
Próximos passos: [1] Ver o diff completo  [2] Fazer commit
```

- **Instalar**: em Actions → Artifacts, baixe **FabricaTerminal-Linux**, descompacte e rode
  `./instalar-terminal.sh` (instala em `~/.local/share/fabrica-terminal` e cria o comando em
  `~/.local/bin/fabrica`; rodar de novo atualiza por cima com segurança). Ou, com Python 3.11+:
  `pipx install .` dentro da pasta do código.
- **Uso**: `fabrica` (conversa), `fabrica "pedido"` (conversa começando pelo pedido),
  `fabrica exec "pedido" --auto` (uma tarefa e sai; `--json` dá um evento por linha, para scripts),
  `fabrica modelos`.
- **Escolher a IA** (vale só para aquela execução): `--local`, `--servidor ollama|llama.cpp|lmstudio`,
  `--url http://pc:8080/v1`, `-m modelo`, `--claude`, `--nuvem gemini|openai|openrouter|groq`.
- **Na conversa**: `/ia`, `/modelos`, `/chave`, `/modo leitura|manual|auto`, `/diff`, `/desfazer`,
  `/historico`, `/testes`, `/status`, `/commit`, `/retomar`, `/nova`, `/compactar`, `/contexto`,
  `/plano <pedido>` (a IA só investiga e mostra o plano; você aprova antes de ela mudar algo),
  `!comando`, `/sair`; digite o número para seguir um dos próximos passos sugeridos. **Tab** completa
  comandos e arquivos; `@arquivo` no pedido anexa o arquivo. **Ctrl+C** interrompe a tarefa.
- **Contexto**: quando a conversa passa de 80% do contexto da IA, ela é resumida sozinha
  (`/compactar` faz na hora). Na IA local, informe o mesmo tamanho do servidor:
  `/contexto 16384` se o Ollama usa `OLLAMA_CONTEXT_LENGTH=16384`.
- **Perguntas**: quando falta uma decisão sua, a Ada pergunta no meio da tarefa (com opções
  numeradas); no app de janela a pergunta abre numa caixa. Em `fabrica exec` ela decide sozinha.
- **Modelos pequenos**: o Fábrica entende nomes de ferramenta e JSON "quase certos" e barra a
  mesma ação repetida várias vezes, parando a tarefa se a IA ficar em ciclo.
- **Chaves de API** (só para a nuvem): ficam no cofre do sistema; em servidor sem cofre, num arquivo
  só seu (permissão 600), ou em variáveis de ambiente (`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`...).
- O estado (`.fabrica/estado.json`) e o histórico de alterações são os mesmos do app de janela:
  dá para começar no Windows e continuar no Linux.

## Instalar

1. Abra a aba **Actions** do repositório → a execução mais recente de
   **Testes e instalador Windows** → em **Artifacts**, baixe **FabricaApp-Instalador**.
2. Descompacte e rode `FabricaApp-Setup-3.6.0.exe`. A instalação não pede senha de
   administrador.

Para publicar uma versão oficial, crie uma tag, por exemplo `v3.6.0`. O instalador
aparece em **Releases**.

### Assinatura digital (opcional)

Sem assinatura, o Windows mostra "O Windows protegeu o computador" na primeira execução
(clique em **Mais informações → Executar assim mesmo**). Para assinar, compre um certificado de
assinatura de código e crie dois segredos no repositório (Settings → Secrets and variables →
Actions): `WINDOWS_CERT_PFX` (o arquivo .pfx em base64) e `WINDOWS_CERT_PASSWORD`. O build passa a
assinar o executável e o instalador sozinho; sem os segredos, esse passo é pulado.

## Primeiro uso

1. **⚙ Config** → cole sua chave do Claude, criada em
   <https://console.anthropic.com/settings/keys>. Se preferir o modelo local, escolha
   **Modelo local**, clique em **Buscar modelos** e selecione um modelo com suporte a
   ferramentas, como `qwen3-coder`.
2. **Importar ZIP** ou **Abrir projeto**. Os ZIPs são extraídos em
   `Documentos\Fabrica App\Projetos`.
3. Escreva a tarefa no Assistente e pressione **Ctrl+Enter**, ou use uma ação rápida
   (Analisar projeto, Corrigir erros, Gerar interface, Explicar código, Sugestões).
4. Antes de desligar o PC não precisa fazer nada: o estado já fica salvo. Se quiser, clique em
   **💾 Salvar**. Na volta, abra o app e clique em **▶ Retomar**.

## Para desenvolvedores

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python run.py                 # abre o app
python -m pytest -q           # testes
pyinstaller packaging\fabrica.spec   # gera dist\FabricaApp\FabricaApp.exe
```

Estrutura:

| Pasta | Conteúdo |
|---|---|
| `fabrica/agent/` | ciclo do agente (`agent.py`), ferramentas (`tools.py`), histórico e Desfazer (`history.py`) |
| `fabrica/providers/` | Claude (`anthropic_provider.py`) e modelo local (`local_provider.py`) |
| `fabrica/core/` | configurações, cofre da chave, máscara de segredos, gasto, importação de ZIP (`workspace.py`), gates (`checks.py`) |
| `fabrica/ui/` | janela principal no layout do mockup, editor de código, Configurações |
| `fabrica/assets/` | banner, avatar e logo (recortados/derivados do mockup) |
| `packaging/` | receita do PyInstaller e do instalador (Inno Setup) |
| `.github/workflows/` | testes no Windows e no Linux, geração do `.exe` e do instalador |

A versão anterior (2.0.3) continua na branch `main`, para consulta. As mudanças e o
motivo de cada uma estão em [`docs/ANALISE.md`](docs/ANALISE.md).
