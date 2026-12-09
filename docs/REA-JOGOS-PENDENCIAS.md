# REA para Jogos — entrega inicial e pendências

Data: 11/11/2026. Branch experimental `feature/rea-qwen-dual-agent`. Não modifica a release estável ou a branch `main`.

## Entregue nesta branch

- Entrada **REA para Jogos** no menu Config e na navegação lateral.
- Janela própria Qt para selecionar arquivos `.cue`, `.bin` e `.iso`, sem alterar a origem.
- Inventário: extensão, tamanho, assinatura inicial de 16 bytes para BIN/ISO.
- Parser básico de texto CUE: diretivas `FILE`, `TRACK` e `INDEX`; verifica existência e tamanho dos arquivos associados.
- Recusa referências CUE que tentem escapar da pasta do CUE; limita CUE a 1 MiB.
- Exportação manual de relatório JSON. Nenhum dado de ROM é enviado a modelos ou serviços externos nessa funcionalidade.
- Testes sintéticos adicionados em `tests/test_rea_games.py` (a execução ainda depende de CI ou ambiente Python/Qt).

**Limitações da primeira entrega:** parser CUE parcial (sem todas as variantes de comandos/encodings); não calcula SHA-256 de BIN grande, não identifica conteúdo do disco nem extrai dados. Não tem integração de IA com os resultados ainda.

## Auditoria das limitações existentes

| Local | Limitação | Efeito |
| --- | --- | --- |
| `app/editor/document.py` | Editor textual tem limite de 2 MiB e não aceita BIN/ISO/CUE | ROM não pode ser aberta pelo editor, mas pode ser selecionada no módulo REA |
| `app/agent/context_builder.py` | Apenas extensões textuais, limite de 60.000 caracteres, 80 arquivos | Não analisa binários em contexto de IA |
| `app/core/workspace.py` | Importação ZIP: 20.000 arquivos e 2 GiB descompactados | Coleções maiores são recusadas; uma ROM de 270 MiB isoladamente não ultrapassa esse limite |
| `app/core/workspace.py` | Checkpoint não calcula SHA-256 para arquivo >50 MiB; iteração limitada a 5.000 arquivos | Evidência de integridade incompleta para ROM grande |
| `app/agent/transaction.py` | Aplica alterações como texto UTF-8 | Não usar para patches binários; exige mecanismo separado com rollback |
| `app/ai/router.py` | IA Ollama recebe prompts textuais | É necessário serializar relatórios verificados em vez de dados binários |
| `app/privacy/external_guard.py` | Pode recusar APIs externas conforme política | Proteção de privacidade, não bloqueio específico de REA |

O aviso de limite ~300 MB no OpenCode **não aparece** como limite geral no gerenciador de workspace do Fábrica App. Investigar separadamente a integração com o OpenCode.

## Testes locais informados pelo usuário

- OpenCode 1.19.5: Qwen3.5 9B chegou a executar ferramenta no projeto REA, mas ocorreram compactações demoradas e a missão não foi concluída.
- Qwen3.5 9B: `ollama ps` mostrou 16.384 tokens de contexto e 12% CPU / 88% GPU.
- Qwen3.5 2B em perfil `qwen35-rea-cpu`: `ollama ps` confirmou **100% CPU**, 4.096 tokens e aproximadamente 2,4 GB carregados.
- `/api/chat` com `think=false`, `num_gpu=0` respondeu `OK`; teste de resumo com três linhas correspondeu aos dados fornecidos.
- Não há ainda troca automática de tarefas entre os modelos ou substituição da compactação interna do OpenCode.

## Pendências por prioridade

1. **P0 — QA da interface:** executar `pytest -q tests/test_rea_games.py tests/test_ui_actions.py` em ambiente com PySide6; teste de abertura/fechamento real no Windows e layouts menores.
2. **P0 — Robustez do CUE:** cobertura de múltiplos arquivos e trilhas, outras encodings/variações de sintaxe, limites de referências e arquivos especiais; melhorar mensagens de erro.
3. **P1 — Evidência verificável:** hash SHA-256 por blocos para imagens grandes, relatório com trilhas e offsets, escrita atômica de JSON e checkpoints com metadados, sem modificar original.
4. **P1 — Leitura de setores:** parser BIN MODE1/MODE2/2352, identificação de ISO 9660 e listagem de arquivos por offset com limites de segurança.
5. **P1 — PS1/MIPS:** identificar PS-X EXE e executáveis relacionados; extrair metadados verificáveis de cabeçalhos, endereços e regiões, sem executar código do jogo.
6. **P1 — IA local:** integrar o relatório verificado ao roteador existente: Qwen3.5 9B como análise principal e Qwen3.5 2B CPU para tarefa leve de resumo/checkpoint. Testar tempo, concorrência e falhas; a IA não pode inventar evidência.
7. **P2 — Workflow:** checkpoints de retomada, controle de fila, recuperação após compactação do OpenCode, monitor de CPU/RAM/VRAM e configuração de diretório correta.
8. **P2 — Patches:** projeto separado de escrita em cópia, diff binário, SHA-256 antes/depois, confirmação explícita e rollback.
9. **P2 — Segurança e distribuição:** fixtures sintéticas, compatibilidade Windows, documentação de uso legítimo, exclusão de ROMs comerciais, imagens ISO, GGUFs, arquivos pessoais e segredos do Git.

## Critérios para dar a REA como concluída

Só após cobertura automatizada de formatos, inspeção de casos sintéticos sem alterações do original, relatório verificável e integração de interface testada. Esta entrega é um **módulo inicial em desenvolvimento**, não uma ferramenta de engenharia reversa completa.
