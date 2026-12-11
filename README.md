# Fábrica — agente de programação com IA local

O Fábrica é um aplicativo desktop (Python + Qt) que funciona como um
**Codex / Claude Code rodando com IA local**. Você abre um projeto, descreve
um objetivo, e o agente lê o código, edita, roda os testes e repete até
cumprir o objetivo. Nada é gravado no projeto sem você aprovar o DIFF, e
tudo pode ser desfeito.

- **IA local primeiro:** llama.cpp (`llama-server`) é o padrão; KoboldCpp, Jan,
  llamafile, LocalAI, MLC LLM, mistral.rs, LM Studio e Ollama também funcionam.
  APIs na nuvem são opcionais e passam por confirmação e remoção de segredos.
- **Alvo:** Ubuntu/Linux. O código específico de Windows fica em
  [`packaging/windows/`](packaging/windows/README.md).

---

## Instalação (Ubuntu)

Requisitos: Python 3.10+, `git` e um servidor de IA local.

```bash
sudo apt install python3 python3-venv git bubblewrap \
  libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 \
  libxcb-util1 libxcb-xkb1 libxkbcommon-x11-0 libegl1 libgl1 libfontconfig1 libdbus-1-3
git clone https://github.com/aldeirdemouracosta-maker/fabrica-app-windows.git fabrica
cd fabrica
packaging/linux/install.sh
```

O instalador não usa `sudo`. Ele cria `.venv` no repositório, o comando
`~/.local/bin/fabrica` e o atalho **Fábrica** no menu de aplicativos.
As bibliotecas `libxcb-*`, `libegl1` etc. são exigidas pelo Qt 6 para abrir janelas
(num Ubuntu sem ambiente gráfico, como o WSL, elas faltam — o instalador detecta e mostra
o comando `apt` exato); `bubblewrap` permite bloquear a rede durante os testes (no Ubuntu 24.04 o AppArmor pode bloqueá-lo: o instalador e o **Diagnóstico rápido** mostram o comando que libera só o bubblewrap). Para remover: `packaging/linux/uninstall.sh`
(configurações e dados são mantidos).

### Servidor de IA (llama.cpp recomendado)

Instale o llama.cpp com suporte a **Vulkan** (funciona em GPUs AMD antigas
como a RX 580, além de NVIDIA/Intel) e inicie o servidor com um modelo GGUF:

```bash
llama-server -m Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf -ngl 99 -c 16384 --jinja --port 8080
```

- `-c 16384` ou mais: o agente precisa de contexto (com 8192 sessões longas ficam limitadas).
- **Robô visual:** o modelo de visão também precisa de `--mmproj` e de `-c 16384` ou mais — cada
  print de tela usa ~10 mil tokens (com 8192 o servidor responde erro 400). Testado de verdade com
  Qwen3-VL-2B (Q4_K_M + `mmproj-F16`) em CPU: o clique e a checagem passaram.
- O Fábrica lê o contexto real do servidor e usa o modelo carregado (perfil com modelo `auto`).
- **Várias GPUs:** `--device Vulkan0,Vulkan1 --split-mode layer --tensor-split 8,4` divide um
  modelo entre placas; ou rode um servidor por GPU (portas diferentes) e escolha qual tarefa vai
  para cada um em **☰ Mais → Modelos por tarefa**.

Confira se o Fábrica vai enxergar o servidor:
```bash
curl -s http://127.0.0.1:8080/v1/models
```

### Ubuntu no WSL (Windows)

O Fábrica roda no Ubuntu do WSL e as janelas aparecem no Windows via **WSLg**
(Windows 11, ou Windows 10 com o WSL atualizado: `wsl --update` no PowerShell).

- **Projetos:** guarde-os dentro do Linux (ex.: `~/projetos`), não em `/mnt/c/...` (muito mais lento).
- **GPU (ex.: RX 580):** dentro do WSL a GPU AMD não é acessada diretamente pelo Vulkan; o
  caminho recomendado é rodar o **llama-server no Windows** (zip `win-vulkan-x64` das releases
  do llama.cpp) e o Fábrica no WSL conectado a ele:
  1. No Windows: `llama-server.exe -m modelo.gguf -ngl 99 -c 16384 --jinja --host 0.0.0.0 --port 8080`
     (permita no firewall quando o Windows perguntar).
  2. No Ubuntu (WSL), descubra o endereço do Windows: `ip route show default | awk '{print $3}'`.
  3. No Fábrica: **IA / APIs** → perfil "llama.cpp" → Endpoint `http://<endereço>:8080/v1` → Salvar → Definir como ativo.
  - No Windows 11 dá para usar `127.0.0.1` direto ativando a rede espelhada: arquivo
    `%UserProfile%\.wslconfig` com `[wsl2]` e `networkingMode=mirrored`, depois `wsl --shutdown`.

### Rodar a partir do código (desenvolvimento)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python run.py            # ou: python run.py /caminho/do/projeto
pytest -q                # testes (sem tela: QT_QPA_PLATFORM=offscreen)
```

---


### Auditoria de segurança (Strix)

Em **Ajustes → Ferramentas → Auditoria de segurança (Strix)** a IA pode auditar a segurança dos
programas feitos aqui com o [Strix](https://github.com/usestrix/strix) (Apache-2.0): agentes que
rodam o programa num sandbox Docker e provam cada falha (XSS, IDOR, injeção…). Peça, por exemplo,
"audite a segurança deste projeto".

- **Só o que é seu:** o alvo é a pasta do projeto (dentro das pastas do Fábrica) ou um endereço
  `localhost` / rede privada. Domínios, IPs públicos e repositórios remotos são **recusados** pelo
  servidor antes de qualquer execução.
- **Precisa de:** Docker rodando e o Strix instalado (`pipx install strix-agent`).
- **Modelo:** use o formato LiteLLM (ex.: `anthropic/claude-sonnet-4-5`). Modelos locais abaixo de
  ~70B rendem pouco nessa tarefa. Há um **teto de gasto por auditoria** (padrão US$ 5).
- **Corrigir:** `/corrigir-seguranca` audita, corrige as falhas mais graves (uma por vez, com
  `run_gates` e teste de regressão), audita de novo e mostra o que foi **corrigido, o que persiste
  e o que é novo** (comparação feita pelo servidor, não pela IA). No máximo 2 rodadas; o que exigir
  decisão sua (trocar biblioteca, mudar API, rotacionar chave vazada) fica numa lista, sem inventar.
- Resultado: lista de falhas por gravidade + relatório em `strix_runs/<nome>` (não vem "sem falhas"
  se a execução não terminou).

## Uso

1. **Abra um projeto**: `▧ Abrir projeto` (pasta) ou `📁 Importar ZIP`, ou `fabrica ~/meu-projeto`.
2. **Escolha a IA** em `IA / APIs` (na primeira execução um assistente detecta o hardware e os servidores).
3. **Escreva um objetivo** no campo do painel direito (seletor **Agente**, o padrão: Enter executa o agente; **Chat**: Enter só conversa) ou use os botões:
   - **▶ Agente: executar objetivo** — ex.: "adicione validação de e-mail no cadastro";
   - **✔ Agente: corrigir até os testes passarem** — roda os testes, corrige e repete até ficarem verdes
     (com o campo vazio, o objetivo é "fazer os testes passarem").
4. Acompanhe cada passo na aba **AGENTE** (pensamento → ação → resultado). **Cancelar IA** interrompe
   a geração no servidor na hora.
5. No fim, revise a aba **DIFF** e clique **Aplicar DIFF** ou **Rejeitar DIFF**.

Outras funções:

| Onde | O que faz |
|---|---|
| Analisar projeto / Explicar código | Análise e explicação pela IA, sem alterar arquivos |
| Chat (seletor **Chat** + Enter) | Conversa livre com a IA; a resposta aparece aos poucos (streaming) |
| `!comando` no chat | Roda um comando seu no projeto (ex.: `!pip install -r requirements.txt`), sem gastar IA; `/enviar [pergunta]` manda o resultado à IA com segredos mascarados |
| `/init`, `/lembrar`, `/memoria`, `/ajuda` no chat | `/init`: a IA escreve o `AGENTS.md` do projeto (revise no DIFF); `/lembrar <fato>`: anota na **memória do projeto** (`.fabrica/memoria.md`), que o agente lê em toda sessão; editar em ☰ Mais → Memória do projeto |
| Editor | Abas, busca, salvar (com checkpoint); botão IA chama o agente para o arquivo aberto |
| Executar gates | Compilação e testes reais do projeto (pytest, npm test, cargo check, go test…) |
| **Histórico** | Checkpoints do projeto; **Restaurar** volta a qualquer um (e pode ser desfeito) |
| **Rollback** | Desfaz a última aplicação de DIFF |
| **Atualização (N)** | Novidades do Fábrica (git), dependências desatualizadas ou com falhas de segurança (OSV.dev), repositórios acompanhados (ex.: llama.cpp); **projetos parecidos** no GitHub/GitLab/Codeberg; resumo pela IA e "Atualizar com o agente" |
| ☰ Mais | **Sessões do agente** (rever, exportar relatório, retomar), **Diagnóstico rápido** (o que falta e como corrigir), Modelos por tarefa, Políticas IA, Benchmark IA, Privacidade, Auditoria, ZIP portátil, Sistema, Recovery, Suporte |

### Como o agente trabalha

A cada passo o modelo responde um JSON (formato garantido por JSON schema
quando o servidor suporta) escolhendo uma ação: `list_files`, `read_file`,
`search`, `edit_file` (troca um trecho exato; com `old` vazio, acrescenta no fim), `write_file`, `run_gates`,
`update_plan` (checklist das etapas, mantido no prompt e mostrado na aba AGENTE),
`remember` (anota um fato duradouro na memória do projeto) ou `finish`. As edições ficam numa cópia em memória; os testes rodam numa cópia
temporária com as edições aplicadas. Limites: 25 passos, parada em respostas
inválidas repetidas ou em repetição, sem comandos de terminal livres e sem
acesso fora da pasta do projeto.

Para funcionar bem com modelos pequenos (7B), o agente recebe um **mapa do código** (principais
classes e funções, via tree-sitter), as **instruções do projeto** (`AGENTS.md`, `CLAUDE.md`,
`.fabrica/instrucoes.md`), só edita arquivos **depois de lê-los** e **vê o trecho resultante** de cada edição (como o Claude Code), aceita edições com **pequenas diferenças de espaço/indentação**, lê
arquivos grandes **por trechos**, **compacta o histórico** quando o contexto enche (resumo do que já leu, editou e do que falhou) e recebe uma **checagem de sintaxe/lint** (Ruff) depois de cada
edição, com **ajustes automáticos seguros** só nas linhas alteradas (espaços no fim, tabs, quebra final, CRLF). Num projeto git, depois de aplicar o DIFF o Fábrica oferece um **commit** só com os arquivos
alterados. Quando o projeto muda, o resultado dos testes aparece como **"⚠ Desatualizado"**.

Ideias inspiradas em projetos abertos (reimplementadas, sem copiar código): Aider (mapa do código,
edição tolerante, commit), SWE-agent (checagem após editar, leitura por trechos) e Aether Agent
(`!comandos`, verificação que vence, sessões, diagnóstico).

---

## Segurança e privacidade

- **Nada muda sem aprovação:** toda alteração da IA vira DIFF; antes de aplicar é criado um checkpoint.
- **Testes isolados:** os gates rodam numa cópia temporária, sem shell, com timeout e cancelamento,
  e **sem rede** quando o sistema permite (bubblewrap ou namespaces do Linux; o card Sandbox mostra o estado real).
  Não é uma sandbox completa de sistema de arquivos.
- **Modos de privacidade:** 100% Offline, Híbrido ou Cloud (☰ Mais → Privacidade), também por projeto.
  No modo Offline nada acessa a internet sozinho.
- **APIs externas:** confirmação antes de enviar, remoção de segredos do texto, chave no cofre do sistema
  (keyring), nunca no JSON; auditoria guarda só metadados.
- **Busca de melhorias:** para registros de pacotes e OSV.dev saem apenas nome e versão das dependências;
  na busca de projetos parecidos saem só palavras-chave geradas pela IA local (nunca o código).

## Onde ficam os dados

| O quê | Onde |
|---|---|
| Configurações | `~/.local/share/fabrica-app/config/` (Windows: `%LOCALAPPDATA%\FabricaApp\config`) |
| Logs, projetos importados, pacotes de suporte | `~/.local/share/fabrica-app/` (Windows: `%LOCALAPPDATA%\FabricaApp`) |
| Checkpoints, transações e relatórios de um projeto | `<projeto>/.fabrica/` |
| Modo portátil | `FABRICA_HOME=/pasta fabrica` guarda tudo em `/pasta` (`config/`, `logs/`, ...) |

---

## Estado do projeto (outubro de 2026)

**Funciona e tem testes automatizados** (`pytest`, 203 testes):
agente com ferramentas e modo "até ficar verde"; integração com servidores
compatíveis com OpenAI e Ollama (contexto real, modelo automático, JSON schema
com fallback); interface que não trava durante chamadas de IA; gates com Python
do projeto e rede bloqueada; checkpoints restauráveis; busca de melhorias;
instalação no Ubuntu; respostas em streaming com cancelamento real; busca de projetos parecidos.

**Testado com llama-server real** (compilado do código-fonte, numa VM Ubuntu com X11 virtual,
modelo minúsculo de pesos aleatórios): instalação do zero, janela, perfil padrão, contexto e
modelo automáticos, chat em streaming, cancelamento, benchmark e o agente rodando 25 passos
com JSON schema sem quebrar e sem alterar arquivos.

**Ainda não validado em condições reais:**
- a qualidade do agente com um modelo treinado (comece com um modelo de código de 7B ou maior);
- consultas ao OSV.dev, às APIs do GitHub e ao Codeberg (bloqueadas no ambiente de
  desenvolvimento; PyPI, busca do GitLab e `git ls-remote` foram testados ao vivo);
- scripts de Windows depois da reorganização (ver `packaging/windows/README.md`).

Todas as etapas planejadas em [`docs/ROADMAP.md`](docs/ROADMAP.md) estão concluídas.

## Estrutura

```
app/agent/     agente: ciclo com ferramentas (session.py), cópia em memória (overlay.py), transações
app/ai/        perfis, roteador de IA, políticas, benchmark
app/gates/     gates (compilação/testes) • app/sandbox/  execução isolada e bloqueio de rede
app/history/   checkpoints restauráveis • app/update/  busca de melhorias
app/ui/        janela principal (layout) + *_actions.py por assunto
packaging/     linux/ (instalação) e windows/ (scripts, PyInstaller, Inno Setup)
docs/          ROADMAP.md e archive/ (histórico das versões anteriores)
```

Regras para quem contribui (pessoas ou agentes de IA): [`AGENTS.md`](AGENTS.md).

## Versão de terminal e IA híbrida

Além do desktop, `python run_cli.py --project CAMINHO` inicia a versão de terminal
Windows/Linux sem Qt. Usa o mesmo núcleo, permite revisar/aplicar/desfazer propostas,
modo local com Ollama/LM Studio/llama.cpp, APIs compatíveis e Claude, e sessões dos
CLIs Codex/Claude/Gemini/Aider/Aether instalados separadamente.

Consulte [o guia de instalação, autenticação e Nuitka](docs/GUIA-TERMINAL.md).

## Correções de outubro de 2026 (janela Windows + terminal Linux)

- **A janela não trava mais enquanto a IA responde**: chat, Analisar, Corrigir erros,
  Gerar interface e Explicar código rodam em segundo plano, com indicação no chat e
  botão **Cancelar IA**.
- **Janela e terminal usam a mesma configuração**: perfis, políticas e logs ficam em
  `%LOCALAPPDATA%\FabricaApp` (Windows) ou `~/.local/share/fabrica-app` (Linux), ou em
  `FABRICA_HOME`. Configurações antigas da pasta do programa são copiadas na primeira
  execução.
- **llama.cpp é o perfil padrão** em instalações novas (`http://127.0.0.1:8080/v1`), com
  modelo `auto` (usa o modelo carregado no servidor). Ollama recebe o tamanho de contexto
  da política da tarefa.
- **Correções da IA mais confiáveis**: até 4096 tokens de resposta para código, aviso claro
  quando a resposta vem cortada, e "Corrigir erros" envia a saída dos testes que falharam.
- **Erros de conexão explicados** na janela e no terminal ("o servidor de IA não respondeu
  em 127.0.0.1:8080…").

## Fábrica Go (versão em Go/Wails)

A pasta [`fabrica-go/`](fabrica-go/README.md) tem a versão em **Go + Wails** (janela nativa e
modo navegador `fabrica-web`, Windows e Linux), com IA local primeiro (llama.cpp), robôs de tela
(Playwright, desktop e **robô visual** Midscene.js), agentes externos e **auditoria de segurança
com o Strix**. É independente do app Python acima; o CI dela é `.github/workflows/fabrica-go.yml`
e só roda quando `fabrica-go/` muda.

## Propostas da IA: o que precisa passar antes de Aplicar

`/propor` (terminal) e o fluxo de propostas pedem JSON com esquema obrigatório (uma nova
tentativa no máximo; depois, erro claro). Depois a proposta passa, nesta ordem, por: **escopo**
(`--arquivos a.py,pasta/`; limites de arquivos/tamanho; suíte de testes e `.fabrica/` protegidas;
rejeição da proposta inteira), **cópia temporária** (sintaxe de `.py/.json/.toml`) e **testes
aprovados por você** (`--teste "cmd"` ou `.fabrica/verify.json`, na cópia, sem rede e com tempo
limite — nunca comandos sugeridos pelo modelo). Estados: *modelo respondeu* → *proposta inválida* /
*testes falharam* / *pronta para aprovação* (com "testes: não verificado" quando não há testes;
`--exigir-testes` trata isso como bloqueio). Em projeto que já tem testes falhando use
`--sem-regressoes` (ou `"mode": "no_regression"` em `.fabrica/verify.json`): os testes rodam também no
original e a proposta só é liberada se nenhum teste que passava deixar de passar **e** algum passar a
passar (mostra "3 → 6 de 28"); se o original não puder ser medido, fica "não verificado". `/aplicar` só libera "pronta", reconfere os hashes dos
originais, pede confirmação, faz backup e permite `/rollback`.

**Segunda tentativa com o resultado da verificação.** Se a primeira proposta for bloqueada (sintaxe, escopo ou testes), o Fábrica envia ao modelo uma única vez o que a verificação encontrou — erros de sintaxe/escopo, nomes dos testes e as linhas de falha do pytest (nunca o código-fonte dos testes) — junto com a proposta anterior. A segunda proposta passa por toda a verificação de novo; no máximo 2 chamadas ao modelo (além da repetição de formato JSON) e a decisão de aplicar continua sendo sua. As linhas de falha podem conter valores esperados dos seus testes; use `--sem-feedback` para desligar.
