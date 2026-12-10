# Fábrica App — Windows e Linux

O mesmo repositório oferece `run.py` (desktop Qt) e `run_cli.py` (terminal sem Qt).
Compartilham roteador de IA, perfis, políticas, auditoria, contexto, propostas,
transações e gates. Não há uma cópia divergente do núcleo.

## Linux

Python 3.10 ou superior. Na raiz do repositório:

```sh
python3 -m venv .venv-cli
.venv-cli/bin/python -m pip install -r requirements-cli.txt
sh linux/fabrica.sh --project /caminho/meu-projeto
```

O terminal usa `~/.local/share/fabrica-app` (ou `XDG_DATA_HOME/fabrica-app`).
`FABRICA_HOME` ou `--home` escolhem outro diretório. Não grava configurações na
pasta de instalação. Para compartilhar configuração com um desktop de desenvolvimento,
informe a raiz do checkout em `--home`.

## Windows

Use `INICIAR_TERMINAL.bat` após instalar as dependências existentes do aplicativo.
No desktop: **Config → Terminal / agentes com login**. A sessão abre em console
separado, com o projeto e a configuração atuais. O painel REGISTRO continua sendo
o registro da aplicação. Distribuições congeladas precisam do terminal instalado
separadamente; o lançador detecta a ausência do script.

## Comandos interativos

| Comando | Efeito |
|---|---|
| `/status` | Pasta, stack, quantidade de arquivos, modo e perfil |
| `/perfis`, `/usar ID` | Listar e selecionar perfil |
| `/modo offline`, `/modo hybrid`, `/modo cloud` | Persistir política global |
| `/analisar pedido` | Analisar contexto do projeto |
| `/propor pedido` | Gerar proposta e mostrar diff, sem aplicar |
| `/diff`, `/rejeitar` | Revisar ou descartar proposta |
| `/aplicar` | Conferir arquivos, mostrar diff e pedir confirmação |
| `/rollback` | Confirmar restauração do backup da última transação da sessão |
| `/gates` | Confirmar execução dos checks existentes |
| `/abrir /pasta` | Mudar projeto e limpar proposta da sessão |
| `/agentes`, `/agente codex` | Ver instalações e abrir CLI externo |
| `/ajuda`, `/sair` | Ajuda e encerramento |

Texto sem barra envia uma consulta ao perfil ativo. Cada consulta é independente;
não há histórico conversacional persistente. Propostas ficam na memória até aplicar
ou encerrar. Se algum arquivo mudar depois do diff, a aplicação exige nova proposta.
Os testes do projeto executam código: o gate pede confirmação e reaproveita a
sandbox existente; isso não constitui bloqueio de rede no sistema operacional.

## IA local

Baixe um modelo de código adequado à memória disponível e execute seu servidor
antes de selecionar o perfil. O aplicativo não treina nem baixa modelos sozinho.

```sh
python run_cli.py profile-add --name "Meu Ollama" --provider ollama --url http://127.0.0.1:11434 --model NOME_INSTALADO
python run_cli.py use "Meu Ollama"
python run_cli.py mode offline
python run_cli.py --project /meu/projeto
```

LM Studio e llama.cpp: `--provider openai_compatible` com
`http://127.0.0.1:1234/v1` ou `http://127.0.0.1:8080/v1` e modelo carregado.
Offline bloqueia destinos fora do loopback, incluindo servidores na LAN. Não segue
redirecionamentos HTTP. Não é isolamento da máquina: um servidor local pode ter
seus próprios recursos de rede. CLIs externos são bloqueados no modo offline estrito.

## Online por API

No desktop, use **IA / APIs**; no terminal, `profile-add --key` solicita a chave
com entrada oculta e grava no keyring do sistema. Nunca passe a chave na linha de
comando. Linux requer um serviço de cofre compatível (por exemplo Secret Service);
se indisponível, configure o cofre ou use login pelo CLI. Não há fallback para JSON
com senha em texto puro.

| Provedor | Tipo | Endpoint |
|---|---|---|
| OpenAI | `openai_compatible` | `https://api.openai.com/v1` |
| Gemini | `openai_compatible` | `https://generativelanguage.googleapis.com/v1beta/openai` |
| Claude | `anthropic` | `https://api.anthropic.com/v1` |

Escolha um ID de modelo disponível na sua conta. Exemplo:

```sh
python run_cli.py profile-add --name "Gemini API" --provider openai_compatible --url https://generativelanguage.googleapis.com/v1beta/openai --model SEU_MODELO --key
python run_cli.py use "Gemini API"
python run_cli.py mode hybrid
```

`python run_cli.py key ID` substitui uma chave pelo cofre. Chaves e OAuth dos CLIs
não são intercambiáveis. A chamada externa solicita aprovação conforme as políticas
de tarefa, projeto e modo global. Custos no aplicativo são estimativas e exigem
preços configurados por perfil; não são limites financeiros do provedor.

## Online por login em CLI

Instale e autentique separadamente os CLIs oficiais de Codex, Claude Code ou Gemini,
conforme suas instruções. O lançador executa `codex`, `claude` ou `gemini` no PATH,
no diretório do projeto, com terminal interativo. O fluxo de autenticação continua
no próprio programa. Não lê nem copia tokens. Aprovação de comandos permanece
nas configurações do CLI; não passa flags para ignorar permissões.

Também reconhece Aider (`aider`) e aether-code (`aether`), como processos externos.
Para Aider com Ollama em modo híbrido:

```sh
python run_cli.py --project /meu/projeto agent aider --model ollama_chat/NOME_INSTALADO --url http://127.0.0.1:11434
```

Aider e demais CLIs têm ferramentas, telemetria, histórico, autenticação e custos
próprios. Não estão sujeitos à auditoria financeira nem à sandbox do Fábrica.
O lançamento respeita bloqueios de modo/projeto e exige confirmação. A integração
é uma sessão em terminal, não um painel de chat embutido ou protocolo de ferramentas.
O workspace web Aether Systems é uma plataforma distinta; não foi incorporado.

## Compilação Nuitka

Primeiro valide o código Python. Em ambiente dedicado no SO de destino:

```sh
python -m pip install -r requirements-cli.txt -r requirements-build.txt
python packaging/windows/build_scripts/build_nuitka.py --dry-run
python packaging/windows/build_scripts/build_nuitka.py
```

Gera uma distribuição standalone de terminal em `dist/terminal`. Exige compilador
C e dependências de construção do Nuitka; o build pode baixar ferramentas auxiliares.
Windows gera binário Windows, Linux gera binário Linux. Não faz compilação cruzada.
Este build não substitui o empacotamento PyInstaller do desktop.

Cython não foi aplicado sem perfil de CPU: esperas de rede e inferência no servidor
não ficam automaticamente mais rápidas. Não há ganho de desempenho medido ainda.

## Referências verificadas

- [Aider com Ollama](https://aider.chat/docs/llms/ollama.html)
- [Aider com LM Studio](https://aider.chat/docs/llms/lm-studio.html)
- [Gemini via protocolo OpenAI](https://ai.google.dev/gemini-api/docs/openai)
- [Claude Messages](https://platform.claude.com/docs/en/api/messages/create)
- [Codex: autenticação](https://developers.openai.com/codex/auth/)
- [Claude Code: autenticação](https://code.claude.com/docs/en/authentication)
- [Gemini CLI: autenticação](https://geminicli.com/docs/get-started/authentication/)
- [aether-code CLI](https://github.com/dannyphantomx64/aether-code)
- [Nuitka](https://nuitka.net/user-documentation/user-manual.html)
