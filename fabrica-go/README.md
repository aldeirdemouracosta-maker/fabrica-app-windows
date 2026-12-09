# Fábrica 3 (Go)

Ambiente de programação com IA local, reescrito em Go. Um programa pequeno (≈13 MB),
sem Python, com **uma tela só**: você escreve o que quer e a IA faz.

- **Janela (Windows):** `Fabrica.exe` (Wails + WebView2, já vem no Windows 10/11).
- **Terminal (Windows, Linux, WSL):** `fabrica-cli` — substitui o Fábrica Agente (Linux).

## Modelos de IA: local ou na nuvem

Ajustes → **Provedor**:

| Provedor | Onde roda | Chave |
|---|---|---|
| **Local** (llama.cpp, LM Studio, Ollama, Jan…) | no seu computador; o código não sai dele | não precisa; o Fábrica acha o servidor sozinho |
| **ChatGPT** (OpenAI), **Claude** (Anthropic), **Gemini** (Google), **Grok** (xAI), DeepSeek, OpenRouter, Groq, Mistral | na nuvem; o código e os pedidos vão para o serviço (pode ser cobrado) | botão **Obter chave…** abre a página do provedor |

O **Modelo** pode ficar em **auto** (prefere modelos de código e evita os especializados, como
os de decompilação, embeddings ou áudio) ou ser escolhido na lista. As chaves ficam só em
`config.json`, na pasta de dados do Fábrica.

## Como usar

1. Abra um servidor de IA (llama-server, LM Studio ou Ollama). O padrão é
   `http://localhost:8080/v1` com o modelo `auto`.
2. Abra o `Fabrica.exe`, clique no nome do projeto no topo e escolha a pasta.
3. Escreva o pedido:

| Você escreve | O que acontece |
|---|---|
| "adicione um placar com recorde salvo em arquivo" | Vira uma **tarefa**: o agente lê, edita, roda os testes e **aplica sozinho** |
| "corrija os testes" | Trabalha até os testes passarem (sem remover testes) |
| "roda os testes" | Roda agora; se falharem, cria a tarefa de correção sozinho |
| "desfaz" / "aplica" / "descarta" | Desfaz a última tarefa / aplica ou descarta a que espera revisão |
| "limpa as tarefas" | Apaga as tarefas encerradas |
| "instale as dependências" | O agente pode rodar comandos no projeto (`pip install…`, `npm install`…) — **você aprova cada um** antes; `git status`, `ls` e parecidos rodam sem perguntar |
| "decompile a função main" | Usa o Ghidra pelo ReVa (veja abaixo) |
| "quais pendências ele tem?", "o jogo funciona?", "tem erros?" | **Análise**: a IA lê o código e roda os testes antes de responder (não altera nada); depois é só pedir "corrija as pendências" |
| uma pergunta ("o que este projeto faz?") | Conversa (com o mapa do código e as últimas tarefas) |

Pedidos curtos de continuação ("agora faça uma por uma", "faça o mesmo no outro arquivo")
funcionam: a tarefa recebe a conversa recente e o resultado das últimas tarefas. Se o
modelo repetir uma ação, o Fábrica avisa e ele muda de estratégia; se mesmo assim travar
ou bater no limite de passos, o cartão diz o que foi feito até ali.

**Conversas (botão "Conversa N" no topo):** um projeto pode ter várias conversas,
cada uma com seu próprio histórico e suas próprias tarefas na tela — para separar "esse
recurso" de "aquele outro" sem misturar o contexto que vai para a IA. Clique para trocar,
**+ Nova conversa** para criar, ✎ para renomear e ✕ para apagar (nunca a última; as
tarefas dela são apagadas, os arquivos do projeto não).

**Arquivos (botão no topo):** painel lateral com a árvore do projeto. Clique num
arquivo para ver o conteúdo; se ele tiver mudança pendente ou recém-aplicada, mostra
o diff colorido em vez do conteúdo inteiro.

Cada tarefa é um cartão com o andamento ao vivo. Os botões aparecem só quando
servem: **Parar** (trabalhando), **Aplicar/Descartar** (esperando revisão),
**Desfazer** (aplicada) e **✕** para apagar. As tarefas antigas ficam em
**Tarefas**, com **Limpar encerradas**. Enquanto o modelo gera, o cartão mostra
"gerando… N tokens". Clique no nome de um arquivo alterado para ver o conteúdo;
**Mostrar no Explorador**, no menu do projeto, abre a pasta. Mudanças esperando revisão
continuam lá mesmo se você fechar o programa.

**Projetos:** clique no nome do projeto no topo para ver os recentes, abrir outra
pasta, **Importar projeto .zip** (descompacta com segurança em
`Documentos\Fabrica\Projetos` e abre) ou **Fechar projeto**. O agente também lê
arquivos `.zip` dentro do projeto: `pacote.zip` lista o conteúdo e
`pacote.zip!pasta/arquivo.py` lê um arquivo de dentro. O **✕** ao lado de um projeto tira ele da lista e apaga
as tarefas dele (os arquivos no disco ficam intactos).

**Ajustes** (em abas): **IA** (provedor, endereço, modelo), **Autonomia** (Automático ou
Sugerir, modo "até os testes passarem", correção automática, AGENTS.md, commit, limite de
passos, pastas permitidas), **Skills e plugins** e **Ferramentas** (agentes de terminal,
robô de tela, ReVa).

### Pastas fora do projeto

Se a IA precisar de outra pasta (ex.: `C:\Projetos\REA-Laboratorio`), o Fábrica
**pergunta uma vez** e lembra a resposta. As pastas permitidas aparecem nos
Ajustes, onde dá para remover.

### Testes de tela ("crie testes de tela")

O Fábrica descobre o tipo de programa e manda o agente escrever testes que apertam os
botões e teclas, com a ferramenta certa. Os testes ficam em `tests/` e passam a rodar
junto com os outros, a cada mudança:

| Programa | Ferramenta | Observação |
|---|---|---|
| Jogo pygame (ex.: tatu-escavador) | pygame sem janela + teclas simuladas | se a lógica estiver toda no laço principal, o agente separa numa classe |
| Janela PySide/PyQt | pytest-qt | cliques sem abrir janela |
| Janela tkinter | tkinter (`invoke()` nos botões) | precisa de tela (no Windows sempre há) |
| Site / app web | Playwright Test | ou o robô de tela, se você passar o endereço |
| Programa .exe do Windows (C#/WinForms…) | pywinauto | só roda no Windows |

Se faltar a ferramenta, o agente pede para rodar o `pip install`/`npm i` (você aprova).

### Assistente e "quem faz" (botão ao lado da caixa de texto)

Um botão só, à esquerda da caixa de texto, escolhe:

- **Assistente** — o jeito de trabalhar (como os assistentes do AionUi e os subagentes do
  Claude Code): 🛠 Programador (padrão), 🔍 Revisor, 🧪 Testador, 🗺 Planejador (divide pedidos
  grandes num `PLANO.md` e faz uma etapa por vez — escreva "prosseguir" para a próxima),
  📝 Documentador e 🛡 Segurança. Para criar o seu, ponha um `.md` em
  `%APPDATA%\Fabrica\assistentes\` ou em `.claude/agents/` do projeto (cabeçalho com `name`,
  `description`, `icon` e `skills`; o texto abaixo são as regras). Plugins com `agents/` também
  trazem assistentes.
- **Quem faz** — o agente do Fábrica (com o modelo dos Ajustes) ou um agente de terminal já
  instalado: **Claude Code**, **Codex**, **Gemini CLI**, **Qwen Code**, **OpenCode** ou **Aider**
  (o Fábrica acha sozinho; a lista fica em Ajustes → Ferramentas). O agente trabalha no
  projeto, o Fábrica compara os arquivos antes e depois e as mudanças seguem o caminho de
  sempre: testes, revisão no nível Sugerir, aplicar com cópia de segurança e **desfazer** (até
  arquivo apagado volta). Cada agente usa a própria conta/assinatura.

Digite **/** na caixa de texto para ver os comandos e skills (setas e Tab completam).

### Skills e plugins

No padrão aberto **SKILL.md** (o mesmo do Claude Code, Codex, OpenHands e AionUi): cada skill é
uma pasta com `SKILL.md` (nome, descrição e instruções). A IA vê só a lista e lê as
instruções de uma skill quando ela combina com o pedido; você também pode chamar direto:
`/revisar-codigo veja o login`.

- **Embutidas:** revisar-codigo, escrever-testes, auditar-seguranca, refatorar, criar-skill, fontes-oficiais, arquitetura.
- **Do projeto:** `.agents/skills/` ou `.claude/skills/` (valem só naquele projeto).
- **Compartilhadas entre agentes:** skills instaladas por ferramentas como o [skills.sh](https://skills.sh)
  em `~/.agents/skills/` (o mesmo lugar que o Claude Code, Codex, Cursor etc. usam, com
  symlink) aparecem no Fábrica sozinhas — não precisa reinstalar.
- **Instalar:** Ajustes → Skills e plugins → cole um link do GitHub (ex.:
  `https://github.com/anthropics/skills`), escolha um `.zip` ou uma pasta → **Instalar**.
  Cada skill pode ser ligada/desligada; as instaladas podem ser removidas (✕).
- **Plugins (formato do Claude Code):** pasta com `plugin.json` (ou `.claude-plugin/plugin.json`),
  `skills/`, `commands/*.md` (viram **/comandos**, com `$ARGUMENTS`), `agents/*.md` (viram
  assistentes) e ferramentas MCP (`mcpServers` ou `.mcp.json`). Repositórios com
  `.claude-plugin/marketplace.json` instalam todos os plugins de uma vez. Plugin que roda
  programas só é instalado com a sua permissão.
- **Comandos soltos:** `.claude/commands/*.md` no projeto ou `%APPDATA%\Fabrica\comandos\`.

### Agendamentos

Ajustes → **Agendamentos** → escreva o pedido, escolha **a cada N minutos**, **cron**
(`0 9 * * *` = todo dia às 9h) ou **uma vez** numa data, e clique em **Agendar**. O Fábrica
dispara o pedido sozinho, como se você tivesse digitado — mas só enquanto **este projeto
está aberto na tela** (é uma janela só; se o projeto estiver fechado na hora certa, o
agendamento espera você abrir de novo e o relógio bater outra vez — nada se perde).

### Tarefas em paralelo (projetos com git)

Ajustes → Autonomia → **Tarefas ao mesmo tempo** (padrão: 1, o de sempre). Com mais de 1
e o projeto usando git, cada tarefa extra roda numa cópia isolada do projeto (um
[git worktree](https://git-scm.com/docs/git-worktree) — inclui o que ainda não foi
commitado), não na pasta real: assim duas tarefas podem trabalhar ao mesmo tempo sem
uma atrapalhar a outra enquanto editam. No fim, as mudanças são remontadas na pasta real,
testadas e aplicadas como sempre. Sem git, é sempre uma de cada vez, não importa o número
aqui — não tem como isolar com segurança.

Duas tarefas que mudam o **mesmo arquivo** ao mesmo tempo não são mescladas: quem aplicar
por último sobrescreve a mudança da outra nesse arquivo (revise antes de aplicar se pedir
duas coisas parecidas em paralelo). Para parar uma tarefa específica, hoje o botão
**Parar** cancela todas as do projeto aberto na tela de uma vez.

### Robô de tela (Playwright)

Deixa a IA testar seu site ou app web como uma pessoa: abre o navegador, clica nos
botões, preenche campos e confere o que aparece.

1. Instale o [Node.js](https://nodejs.org) (versão LTS).
2. Ajustes → **Ativar robô de tela** (opcional: **Mostrar o navegador** para ver os cliques).
3. Peça, por exemplo: "teste todos os botões do site em http://localhost:3000" ou
   "abra http://localhost:5173, faça login com teste/123 e confira se aparece o painel".

Usa o servidor MCP oficial da Microsoft (`@playwright/mcp`, licença Apache-2.0, versão
fixa); no Windows abre o Edge, que já vem instalado. Na primeira vez o `npx` baixa o
robô. As ferramentas do navegador só entram no pedido quando ele fala de site,
página, botão, tela, http/localhost…

### Ghidra + ReVa (engenharia reversa)

1. Instale o Ghidra 12+ e a extensão [ReVa](https://github.com/cyberkaida/reverse-engineering-assistant).
2. No Ghidra, abra um projeto e ative o ReVa.
3. Mude a porta do ReVa para **8090** (Edit → Tool Options → ReVa): a 8080 é do llama-server.
4. No Fábrica, Ajustes → **Conectar ao ReVa** (`http://localhost:8090/mcp/message`).

As ferramentas do ReVa (listar funções, decompilar, renomear, referências…)
passam a fazer parte do agente quando o pedido fala de binário, Ghidra,
decompilar etc. (nos outros pedidos ficam de fora, para não lotar o contexto do modelo). Se as duas portas forem iguais, o Fábrica avisa no topo.

### Tool calling nativo

Por padrão, o Fábrica pede ao modelo para chamar uma ferramenta diretamente (tool
calling da API, como o Claude Code e o Codex fazem), em vez de só pedir um JSON livre
no texto — costuma ser mais confiável com modelos fortes. Se o servidor não entender
(llama.cpp, LM Studio e Ollama variam), o Fábrica percebe sozinho na primeira tentativa
e volta para o jeito de sempre (JSON com schema) pelo resto da tarefa — nada trava. Para
desligar e sempre usar o jeito de sempre, Ajustes → IA → desmarque a opção.

## Terminal

```sh
fabrica-cli ~/meu-projeto                 # conversa e tarefas
fabrica-cli -p "corrija os testes" .      # um pedido e sai
```

Comandos: `/tarefas`, `/apagar N`, `/limpar`, `/parar`, `/status`, `/abrir PASTA`, `/sair`.

## No navegador (Linux sem janela, WSL)

`fabrica-web` abre a mesma tela no navegador, em `http://127.0.0.1:8765`
(só acessível no próprio computador).

## Onde ficam os dados

`%APPDATA%\Fabrica` (Windows) ou `~/.config/Fabrica` (Linux), ou `FABRICA_HOME`:
`config.json`, `tarefas.json`, `pendentes/` (mudanças esperando revisão) e
`checkpoints/` (cópias para desfazer). Nada é
gravado dentro do projeto além das mudanças que você pediu.

## Desenvolvimento

```sh
go test ./internal/...                       # testes (IA e ReVa simulados)
go build -o fabrica-cli ./cmd/fabrica-cli    # terminal
# janela, a partir do Linux ou do Windows:
GOOS=windows go build -tags desktop,production -ldflags "-H windowsgui -s -w" -o Fabrica.exe .
```

`e2e/run.sh` roda o **robô de teste da tela** (Playwright): abre a tela real
pelo `fabrica-web`, com uma IA falsa (`e2e/fakeai`), e clica em todos os botões
(Ajustes, abrir/remover projeto, aplicar, desfazer, descartar, parar, aprovar
comando, ver arquivo, limpar tarefas…), conferindo a tela e os arquivos.

O GitHub Actions (`fabrica-go.yml`) roda os testes, o robô da tela e publica `Fabrica.exe` e
`fabrica-cli` como artefatos a cada push.

| Pacote | Função |
|---|---|
| `internal/agent` | Laço do agente, edições em memória, diff |
| `internal/gates` | Detecta e roda compilação/testes (Go, Python, Node, Rust) numa cópia |
| `internal/checkpoint` | Aplicar com cópia de segurança e desfazer |
| `internal/tasks` | Tarefas (fila, apagar, limpar) |
| `internal/intent` | Pedidos em português → ações |
| `internal/mcpx` | Servidores MCP (ReVa) com o SDK oficial de Go |
| `internal/workspace` | Projeto e pastas permitidas |
| `internal/agents` | Agentes de terminal (Claude Code, Codex, Gemini CLI…) como motor das tarefas |
| `internal/snapshot` | Foto dos arquivos antes/depois de um agente externo |
| `internal/skills` | Skills, plugins, assistentes e /comandos (formato do Claude Code) |
| `internal/ai` | Cliente OpenAI-compatível: tool calling nativo (com fallback), JSON schema, streaming |
| `internal/convo` | Conversas de um projeto (histórico e tarefas separados) |
| `internal/schedule` | Agendamentos (cron, intervalo, uma vez) |
| `internal/gitx` | Git: commit/revert automático e worktree isolado para tarefas em paralelo |
| `internal/engine` | Junta tudo; usado pela janela e pelo terminal |

Ainda não feito nesta versão (estava no Fábrica Python): editor de código embutido,
benchmark, privacidade por projeto, pacote de suporte e instalador.
