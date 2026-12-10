# FÁBRICA - APP 2.0 — Guia rápido

## 1. Primeira execução
Na primeira abertura, o assistente detecta:
- sistema;
- CPU/RAM;
- GPU;
- Vulkan;
- Ollama;
- LM Studio;
- llama.cpp.

Você pode escolher IA local ou configurar API externa.

## 2. Abrir projeto
Use:
- `ABRIR PROJETO`
- `IMPORTAR ZIP`

O Explorer mostra os arquivos do projeto.

## 3. Editor
O editor suporta:
- múltiplas abas;
- busca;
- realce leve de sintaxe;
- checkpoint antes de salvar;
- integração Editor → IA → DIFF.

## 4. IA
Menu `IA / APIs`:
- Ollama;
- LM Studio;
- llama.cpp;
- endpoint OpenAI-compatible;
- API externa com chave.

Menu `Modelos por tarefa` permite definir modelos diferentes para:
- chat;
- código;
- análise;
- UI;
- correção;
- tarefas leves.

## 5. Segurança
Fluxo:
1. checkpoint;
2. proposta;
3. DIFF;
4. revisão;
5. aplicar ou rejeitar;
6. rollback.

## 6. Sandbox
Inclui:
- cópia temporária do projeto;
- `shell=False`;
- timeout;
- cancelamento;
- controle de árvore de processos;
- Windows Job Objects quando disponíveis.

A rede não é bloqueada no nível do SO nesta versão.

## 7. Gates
Executa verificações por stack e envia problemas para a aba `PROBLEMAS`.

## 8. Privacidade
Modos:
- 100% Offline;
- Híbrido;
- Cloud.

Há:
- política por projeto;
- bloqueio de IA externa;
- confirmação de chamada externa;
- redaction de segredos;
- auditoria local.

## 9. Benchmark
O benchmark de IA mede:
- TTFT;
- duração total;
- tokens/s quando o backend fornece métricas.

Modos:
- Econômico;
- Equilibrado;
- Máximo.

## 10. Recovery
Use `Recovery` para restaurar arquivos de configuração a partir de backups `.bak`.
