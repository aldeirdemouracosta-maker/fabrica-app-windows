# Implementação Windows / Linux e IA híbrida

Data: 19/10/2026. Implementação validada no Windows e no Ubuntu.

## Entregue

- Frontend terminal `app/cli.py` e `run_cli.py`, sem dependência de Qt.
- Núcleo compartilhado de análise, contexto, propostas, diff, transações, rollback e gates.
- Configuração persistente por usuário, selecionável por `FABRICA_HOME` ou `--home`.
- Sessão interativa com comandos em português e consultas individuais à IA.
- Perfis locais Ollama e OpenAI compatible (LM Studio e llama.cpp).
- APIs OpenAI compatible, Gemini pelo endpoint compatível e Claude via Messages.
- Chaves no keyring do sistema, entrada oculta, sem parâmetro de linha de comando com segredo.
- CLI de configuração de perfis e seleção do modo global.
- Sessões externas de Codex, Claude Code, Gemini CLI, Aider e aether-code pelo PATH.
- Entrada no menu desktop para abrir console real com o mesmo projeto e configuração.
- Bloqueio offline por destino, inclusive APIs sem chave; sem redirecionamento HTTP.
- Revisão antes da escrita; rejeição, confirmação e detecção de arquivos alterados após o diff.
- Lançadores Windows/Linux, receitas Nuitka e workflow CI para ambos os sistemas.

## Verificação

- Windows: **178 testes aprovados**, um aviso de API Qt depreciada, sem falhas.
- Ubuntu 24.04 via WSL, Python 3.12: **35 testes aprovados** de terminal e núcleo,
  sem instalar Qt. Ajuda do lançador executada no Linux.
- Nuitka 4.3.1 com MSVC 14.3: **166 arquivos C compilados**, distribuição standalone
  Windows criada. Executável testado fora do checkout com configuração temporária:
  ajuda, status, gravação do modo offline, criação/seleção de perfil e geração real
  com Ollama (`qwen2.5-coder:0.5b`) passaram.
  O comando de análise foi executado sobre o próprio repositório, incluindo seu
  ambiente Linux, sem o WinError 1920. Relatório: `audit-desktop/regressao-contexto.json`.
- Binário Linux não compilado; a execução Python no Ubuntu foi validada.
- Login real dos CLIs, APIs pagas e gravação de chaves pelo binário não foram testados.

Os resultados finais estão nos relatórios JUnit `audit-desktop/testes-terminal.xml`
e `audit-desktop/testes-linux.xml`, conforme gerados no ambiente de validação.
Os testes online usam respostas controladas: não consomem créditos nem comprovam
acesso a modelos de uma conta real.

Consulta local real em Windows: `qwen2.5-coder:0.5b`, servidor Ollama existente,
modo offline, configuração temporária. Retornou uma função `add(a, b)` válida
em 10,18 segundos. Isso comprova geração local, não qualidade de engenharia em
projetos complexos, nem ganho de desempenho de compilação.

## Limites explícitos

Correção posterior: a leitura de contexto agora poda ambientes `.venv*`, `venv-*`,
ambientes identificados por `pyvenv.cfg`, links e junctions antes da enumeração.
Entradas inacessíveis (inclusive WinError 1920 nos links WSL) são ignoradas.
A mesma enumeração é usada pelo workspace e pelo gate de segurança; a sandbox
também exclui os ambientes `.venv*`. Cinco testes de regressão foram acrescentados.
O binário corrigido foi gerado em `dist/terminal-fix/run_cli.dist` para preservar
sessões abertas da compilação anterior.

- Login, assinatura e instalação dos CLIs são gerenciados pelos respectivos fornecedores.
- Nenhuma chave foi criada, extraída ou reutilizada nesta implementação.
- Sessões externas operam no console; não estão embutidas no chat gráfico.
- Orçamento, logs de ferramentas e isolamento dos CLIs pertencem aos próprios CLIs.
- O workspace web Aether Systems não foi incorporado; `aether` é o pacote CLI separado.
- Offline restringe chamadas de IA pelo aplicativo; não é um firewall do sistema operacional.
- Propostas integradas exigem revisão; não há execução autônoma irrestrita de comandos.
- Sem treinamento/fine-tuning de modelo. A qualidade depende do modelo escolhido e do contexto.
- Cython não foi aplicado e não há aceleração medida de inferência.
- O desktop mantém o empacotamento PyInstaller existente; a receita Nuitka adicionada é do terminal.

Consulte [GUIA-TERMINAL.md](GUIA-TERMINAL.md) para execução e autenticação.
