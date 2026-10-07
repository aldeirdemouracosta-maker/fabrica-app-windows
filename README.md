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
sudo apt install python3 python3-venv git libxcb-cursor0 bubblewrap
git clone https://github.com/aldeirdemouracosta-maker/fabrica-app-windows.git fabrica
cd fabrica
packaging/linux/install.sh
```

O instalador não usa `sudo`. Ele cria `.venv` no repositório, o comando
`~/.local/bin/fabrica` e o atalho **Fábrica** no menu de aplicativos.
`libxcb-cursor0` é exigido pelo Qt 6 para abrir janelas; `bubblewrap` permite
bloquear a rede durante os testes. Para remover: `packaging/linux/uninstall.sh`
(configurações e dados são mantidos).

### Servidor de IA (llama.cpp recomendado)

Instale o llama.cpp com suporte a **Vulkan** (funciona em GPUs AMD antigas
como a RX 580, além de NVIDIA/Intel) e inicie o servidor com um modelo GGUF:

```bash
llama-server -m Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf -ngl 99 -c 16384 --jinja --port 8080
```

- `-c 16384` ou mais: o agente precisa de contexto (com 8192 sessões longas ficam limitadas).
- O Fábrica lê o contexto real do servidor e usa o modelo carregado (perfil com modelo `auto`).
- **Várias GPUs:** `--device Vulkan0,Vulkan1 --split-mode layer --tensor-split 8,4` divide um
  modelo entre placas; ou rode um servidor por GPU (portas diferentes) e escolha qual tarefa vai
  para cada um em **☰ Mais → Modelos por tarefa**.

Confira se o Fábrica vai enxergar o servidor:
```bash
curl -s http://127.0.0.1:8080/v1/models
```

### Rodar a partir do código (desenvolvimento)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python run.py            # ou: python run.py /caminho/do/projeto
pytest -q                # testes (sem tela: QT_QPA_PLATFORM=offscreen)
```

---

## Uso

1. **Abra um projeto**: `▧ Abrir projeto` (pasta) ou `📁 Importar ZIP`, ou `fabrica ~/meu-projeto`.
2. **Escolha a IA** em `IA / APIs` (na primeira execução um assistente detecta o hardware e os servidores).
3. **Escreva um objetivo** no campo do painel direito e use o agente:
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
| Chat (Enter no campo de mensagem) | Conversa livre com a IA; a resposta aparece aos poucos (streaming) |
| Editor | Abas, busca, salvar (com checkpoint); botão IA chama o agente para o arquivo aberto |
| Executar gates | Compilação e testes reais do projeto (pytest, npm test, cargo check, go test…) |
| **Histórico** | Checkpoints do projeto; **Restaurar** volta a qualquer um (e pode ser desfeito) |
| **Rollback** | Desfaz a última aplicação de DIFF |
| **Atualização (N)** | Novidades do Fábrica (git), dependências desatualizadas ou com falhas de segurança (OSV.dev), repositórios acompanhados (ex.: llama.cpp); **projetos parecidos** no GitHub/GitLab/Codeberg; resumo pela IA e "Atualizar com o agente" |
| ☰ Mais | Modelos por tarefa, Políticas IA, Benchmark IA (tokens/s), Privacidade, Auditoria, ZIP portátil, Sistema, Recovery, Suporte |

### Como o agente trabalha

A cada passo o modelo responde um JSON (formato garantido por JSON schema
quando o servidor suporta) escolhendo uma ação: `list_files`, `read_file`,
`search`, `edit_file` (troca um trecho exato), `write_file`, `run_gates` ou
`finish`. As edições ficam numa cópia em memória; os testes rodam numa cópia
temporária com as edições aplicadas. Limites: 25 passos, parada em respostas
inválidas repetidas ou em repetição, sem comandos de terminal livres e sem
acesso fora da pasta do projeto.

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
| Configurações | `~/.config/fabrica/` |
| Logs, projetos importados, pacotes de suporte | `~/.local/share/fabrica/` |
| Checkpoints, transações e relatórios de um projeto | `<projeto>/.fabrica/` |
| Modo portátil | `FABRICA_HOME=/pasta fabrica` guarda tudo em `/pasta` |

---

## Estado do projeto (outubro de 2026)

**Funciona e tem testes automatizados** (`pytest`, 162 testes):
agente com ferramentas e modo "até ficar verde"; integração com servidores
compatíveis com OpenAI e Ollama (contexto real, modelo automático, JSON schema
com fallback); interface que não trava durante chamadas de IA; gates com Python
do projeto e rede bloqueada; checkpoints restauráveis; busca de melhorias;
instalação no Ubuntu; respostas em streaming com cancelamento real; busca de projetos parecidos.

**Ainda não validado em condições reais:**
- o agente com um LLM de verdade (os testes usam um modelo simulado; a qualidade
  depende do modelo — comece com um modelo de código de 7B ou maior);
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
