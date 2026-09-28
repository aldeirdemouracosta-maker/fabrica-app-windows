# Fábrica App 3.0 — agente de programação para Windows 10 e 11

Você descreve a tarefa em português. O agente lê o projeto, edita arquivos, roda testes
e comandos e corrige o que falhar, até terminar. É a mesma ideia do Codex e do Claude Code,
numa janela simples em português.

## Tela

A interface segue o mockup aprovado (`docs/mockup_reference.png`):
- **no topo**: status da IA, uso de CPU, RAM e GPU (a GPU só aparece em placas NVIDIA);
- **à esquerda**: o menu (Início, Projeto, Conclusão, Agente IA, Execução Segura, Alterações,
  Editor de Código, Gates e Testes, Sistema, Configuração);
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
- **Duas opções de IA**:
  - **Claude na nuvem** (padrão): o mais capaz, pago por uso. Precisa de uma chave de API.
  - **Modelo local** (Ollama ou LM Studio): grátis e sem internet. Nada sai do seu PC.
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

## Instalar

1. Abra a aba **Actions** do repositório → a execução mais recente de
   **Testes e instalador Windows** → em **Artifacts**, baixe **FabricaApp-Instalador**.
2. Descompacte e rode `FabricaApp-Setup-3.0.0.exe`. A instalação não pede senha de
   administrador.

Para publicar uma versão oficial, crie uma tag, por exemplo `v3.0.0`. O instalador
aparece em **Releases**.

## Primeiro uso

1. **⚙ Config** → cole sua chave do Claude, criada em
   <https://console.anthropic.com/settings/keys>. Se preferir o modelo local, escolha
   **Modelo local**, clique em **Buscar modelos** e selecione um modelo com suporte a
   ferramentas, como `qwen3-coder`.
2. **Importar ZIP** ou **Abrir projeto**. Os ZIPs são extraídos em
   `Documentos\Fabrica App\Projetos`.
3. Escreva a tarefa no Assistente e pressione **Ctrl+Enter**, ou use uma ação rápida
   (Analisar projeto, Corrigir erros, Gerar interface, Explicar código).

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
