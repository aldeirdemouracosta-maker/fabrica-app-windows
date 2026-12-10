# FÁBRICA - APP v1.4 Preview — Benchmark Real de IA

## Implementado
- benchmark real por modelo Ollama;
- streaming do `/api/generate`;
- medição de TTFT (tempo até primeiro fragmento);
- leitura de `eval_count`;
- leitura de `eval_duration`;
- cálculo de tokens/s usando métricas do Ollama;
- duração total da geração;
- suporte básico a endpoints OpenAI-compatible;
- cache persistente de benchmarks;
- botão `Benchmark IA`;
- execução de um modelo ou todos os modelos;
- modos:
  - Econômico;
  - Equilibrado;
  - Máximo;
- aplicação do modo ao roteamento por tarefa;
- modelos `TOO_LARGE` nunca são escolhidos automaticamente.

## Observações
Para Ollama, tokens/s usa a métrica nativa `eval_count / eval_duration`.
Para endpoints OpenAI-compatible sem métrica de duração de avaliação,
tokens/s é apenas uma aproximação usando `completion_tokens / duração total`.

## Próximo ciclo
v1.5:
- execução do benchmark em thread para não bloquear a UI;
- botão cancelar benchmark;
- gráfico histórico de desempenho;
- temperatura/contexto configuráveis por tarefa;
- detecção de regressão de desempenho;
- exportar relatório de hardware + IA.
