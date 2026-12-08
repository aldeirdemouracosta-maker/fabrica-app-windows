# FÁBRICA - APP — Windows v0.1

Protótipo funcional inicial do Fábrica App para Windows 10/11.

## Objetivo
Transformar a interface aprovada em uma aplicação real e modular, preparada para:
- projetos locais;
- assistente IA local via Ollama/llama.cpp;
- editor de código;
- terminal;
- análise de projeto;
- gates/testes;
- sandbox;
- build/exportação.

## Executar
```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py
```

## Estrutura
- `app/ui`: janela principal e tema.
- `app/core`: estado e controladores.
- `app/ai`: integração com IA local.
- `app/hardware`: telemetria CPU/RAM.
- `app/terminal`: terminal interno.
- `app/builders`: build/exportação.
- `workspace/projetos`: projetos do usuário.
- `docs/mockup_reference.png`: mockup visual aprovado.

## Estado atual
Versão v0.1: shell funcional da interface. Os botões principais já têm handlers,
logs no terminal e estrutura pronta para implementação real por módulos.


## v0.2 — Workspace real
- abertura real de diretórios;
- importação segura de ZIP;
- proteção contra Zip Slip;
- limite de arquivos e tamanho descompactado;
- detecção automática de stack;
- detecção de manifests;
- Explorer preenchido com arquivos reais;
- checkpoint inicial em `.fabrica/checkpoints/`;
- testes unitários.

Execute os testes com:

```powershell
pytest -q
```


## v0.3 — Agente de Engenharia
O agente agora consegue montar contexto textual do projeto, analisar via Ollama,
gerar uma proposta de arquivos completos em JSON, mostrar um DIFF e somente aplicar
as alterações após confirmação do usuário.

Cada aplicação cria backup em `.fabrica/transactions/<id>/`, permitindo rollback.
O agente não pode escrever fora do projeto nem dentro de `.fabrica`.


## v0.4 — Gates reais
O card **GATES** agora executa verificações reais em thread separada.
Para Python, o aplicativo roda `compileall` e, quando existe `tests/`, `pytest`.
Também existe detecção inicial para Node, Rust, C/C++, Java, Go e .NET.

Os gates são definidos pelo próprio aplicativo: a IA não pode injetar comandos
arbitrários. A execução usa `shell=False`, timeout e diretório de trabalho limitado
ao projeto.

**Observação:** isto ainda não é uma sandbox de sistema operacional completa.


## v0.5 — Execução segura por processo
Os gates agora rodam sobre uma **cópia temporária do projeto**, com `shell=False`,
timeout e encerramento da árvore de processos. Assim, testes e builds não modificam
diretamente o projeto original.

O painel Sandbox foi corrigido para mostrar somente garantias reais:
**a rede ainda não é bloqueada no nível do Windows** nesta versão.


## v0.6 — Controle Windows e Release
No Windows, a sandbox tenta usar **Job Objects** para controlar o grupo de processos
e aplicar limite de memória. Há também cancelamento manual dos Gates.

Foi adicionado o primeiro empacotador de release: **Gerar ZIP portátil**, que cria
o artefato, manifesto e SHA-256 sem incluir `.git`, `.fabrica`, ambientes virtuais
ou caches.


## v0.7 — Editor de Código real
O Explorer agora abre arquivos no editor interno por duplo clique.
Há realce de sintaxe leve, busca, linha/coluna, salvamento com checkpoint
e integração direta **Editor → IA → DIFF**.

Arquivos binários e arquivos de texto maiores que 2 MiB são recusados pelo editor interno.


## v0.8 — IA Local ou API com chave

O botão **IA / APIs** permite escolher entre:

- Ollama local;
- LM Studio local;
- llama.cpp local;
- endpoint compatível com OpenAI;
- API externa com chave.

A chave não é gravada no `ai_profiles.json`. Ela é enviada para o `keyring`,
que no Windows normalmente utiliza o **Windows Credential Manager**.

A aplicação inteira usa agora um `AIRouter`, então o Agente de Engenharia,
o Editor e o restante da Fábrica usam automaticamente o perfil ativo.


## v0.9 — Descoberta e roteamento de modelos
O Fábrica App agora descobre automaticamente modelos em **Ollama** e em
servidores **OpenAI-compatible** (LM Studio, llama.cpp e outros).

Também existe o botão **Modelos por tarefa**, permitindo escolher um perfil/modelo
diferente para chat, código, análise, interface, correção e tarefas leves.

O `AIRouter` resolve automaticamente qual modelo usar em cada operação.

# v1.0 Alpha

O Fábrica App agora inclui editor com múltiplas abas, integração Gates → Problemas → arquivo/linha, histórico visual de checkpoints e scripts de build para Windows com PyInstaller.

## Gerar executável no Windows

```powershell
build_scripts\build_windows.ps1
```

Saída esperada:

```text
dist\Fabrica-App\Fabrica-App.exe
```

A compilação do executável Windows deve ser feita no próprio Windows.


# v1.1 Preview

Melhorias de produto:
- logs persistentes;
- restauração automática de sessão;
- suporte melhor a DPI;
- verificação de atualização preparada;
- instalador Inno Setup preparado.

## Build do instalador

```powershell
build_scripts\build_installer.ps1
```

Isso gera o aplicativo com PyInstaller e depois chama o Inno Setup 6.


# v1.2 Preview — Primeira inicialização

Agora o Fábrica App possui um assistente de primeira execução que:
- detecta hardware;
- procura GPU e Vulkan;
- procura Ollama, LM Studio e llama.cpp;
- recomenda um backend local;
- permite selecionar o perfil de IA inicial;
- testa a conexão.

Também existe o botão **Sistema** para repetir o diagnóstico a qualquer momento.


# v1.3 Preview — Hardware Intelligence

O botão **Hardware IA** agora:
- consulta modelos Ollama já instalados;
- estima adequação à RAM/VRAM;
- recomenda modelos por tarefa;
- pode aplicar o roteamento automaticamente;
- executa um benchmark leve e offline de CPU/memória.

As recomendações são heurísticas e explicáveis; o programa não afirma desempenho
em tokens/s sem medir inferência real.


# v1.4 Preview — Benchmark real de IA

O botão **Benchmark IA** mede inferência local de verdade.

Para modelos Ollama:
- TTFT;
- duração total;
- `eval_count`;
- `eval_duration`;
- tokens/s real informado pelas métricas do Ollama.

Os resultados ficam em `config/inference_benchmarks.json`.

Também existem três modos automáticos:
- **Econômico**
- **Equilibrado**
- **Máximo**

Cada modo pode atualizar o roteamento de chat, código, análise, UI, correção e tarefas leves.


# v1.5 Preview — Benchmark Pro

O benchmark agora roda em thread e não congela a interface.

Recursos:
- cancelar benchmark;
- gráfico de histórico de tokens/s;
- detecção de regressão;
- exportação de relatório Hardware + IA;
- histórico persistente de medições.

Quedas de desempenho são comparadas com a média recente e sinalizadas como
`WARNING` ou `REGRESSION`.


# v1.6 Preview — Políticas de IA

O Fábrica App agora possui **Políticas IA** por tarefa:
- temperatura;
- limite de geração;
- contexto desejado;
- permissão de API externa;
- fallback opcional.

Também há:
- orçamento diário opcional;
- custo estimado por perfil;
- auditoria local de chamadas;
- botão **Auditoria IA**.

A auditoria guarda apenas metadados e não grava o conteúdo de prompts ou respostas.


# v1.7 Preview — Modos de Privacidade

Agora existem três modos globais:
- **100% Offline**
- **Híbrido**
- **Cloud**

Também há política por projeto, confirmação de chamadas externas e redaction de
possíveis segredos antes de enviar conteúdo para APIs externas.


# v1.8 Preview — Hardening

Nesta versão:
- configurações usam escrita atômica;
- backups `.bak` são mantidos;
- existe tela **Recovery**;
- encerramentos não limpos são detectados;
- redaction cobre mais tipos de segredo;
- confirmação externa foi centralizada para os fluxos comuns.


# v1.9 RC — Windows Validation

A aplicação agora possui `validate_windows.py` e o botão **Validar Windows**.

No Windows:

```powershell
python validate_windows.py
build_scripts\build_windows.ps1
build_scripts\build_installer.ps1
```

O build executa validação estrutural e smoke test do executável gerado.
A validação real de Win32, Job Objects e Inno Setup só pode ser concluída em Windows.


# FÁBRICA - APP 2.0.0 Stable

A linha 2.0 congela o escopo principal do Fábrica App.

Documentação final:
- `docs/INSTALL-WINDOWS.md`
- `docs/USER-GUIDE.md`
- `docs/SECURITY-NOTES.md`
- `docs/RELEASE-NOTES-2.0.0.md`
- `docs/RELEASE-CHECKLIST.md`

Antes de distribuir amplamente, execute o checklist em Windows 10/11 real.

## Versão de terminal e IA híbrida

Além do desktop, `python run_cli.py --project CAMINHO` inicia a versão de terminal
Windows/Linux sem Qt. Usa o mesmo núcleo, permite revisar/aplicar/desfazer propostas,
modo local com Ollama/LM Studio/llama.cpp, APIs compatíveis e Claude, e sessões dos
CLIs Codex/Claude/Gemini/Aider/Aether instalados separadamente.

No desktop: **Config → Terminal / agentes com login**.
Consulte [o guia de instalação, autenticação e Nuitka](docs/GUIA-TERMINAL.md).

## Correções de outubro de 2026 (janela Windows + terminal Linux)

- **A janela não trava mais enquanto a IA responde**: chat, Analisar, Corrigir erros,
  Gerar interface e Explicar código rodam em segundo plano, com indicação no chat e
  botão **Parar**.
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

## Automação da IA (menos botões)

Escreva no campo do assistente o que você quer, como faria com o Claude Code ou o Codex:

| Você escreve | O que acontece |
|---|---|
| "adicione validação de e-mail no cadastro", "refatore calc.py…" | O **agente** conduz o ciclo inteiro — lê os arquivos, edita, roda os testes e corrige — e mostra cada passo na aba **AGENTE** |
| "corrija os testes", "faça os testes passarem" | O agente trabalha até os testes ficarem verdes (sem remover testes) |
| "roda os testes", "desfaz", "aplica", "descarta", "analisa o projeto", "crie o AGENTS.md" | Viram a ação correspondente, sem procurar botão |
| Uma pergunta ("o que faz este projeto?") | Vai para o chat |

**Níveis de autonomia** (Config → **Automação IA…**):
- **Automático** (padrão): aplica o resultado com backup, roda os testes e resume no chat. **Rollback** desfaz.
- **Sugerir**: o ciclo é o mesmo, mas o resultado fica na aba **DIFF** para você aprovar.

Com arquivos não salvos no editor, o resultado sempre fica como proposta.

**Automações por evento** (cada uma pode ser desligada):
- ao **abrir um projeto**: análise automática e criação do `AGENTS.md` se ele não existir;
- ao **salvar um arquivo**: testes em segundo plano e, se quebrarem, correção automática
  (uma tentativa por salvamento);
- **Fila de tarefas** (Config → **Fila de tarefas…**): um objetivo por linha, executados em
  sequência, com relatório em `.fabrica/relatorios/`.

Antes de cada execução aparece uma janela com essas opções; desmarque "Mostrar estas opções
antes de iniciar" para pular. Com llama.cpp, o agente usa JSON schema (saída sempre válida).
