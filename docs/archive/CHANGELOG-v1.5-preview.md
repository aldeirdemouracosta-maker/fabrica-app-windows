# FÁBRICA - APP v1.5 Preview — Benchmark Pro

## Implementado
- benchmark em `QThread`;
- interface não fica bloqueada durante a execução;
- botão Cancelar;
- cancelamento cooperativo;
- histórico persistente por modelo;
- gráfico simples de tokens/s;
- detecção de regressão:
  - OK
  - WARNING
  - REGRESSION
  - INSUFFICIENT
- comparação da execução atual com média recente;
- exportação de relatório Hardware + IA em JSON;
- manutenção dos modos Econômico / Equilibrado / Máximo.

## Regressão
Por padrão:
- queda >= 10%: WARNING;
- queda >= 20%: REGRESSION.

São necessários pelo menos 3 benchmarks válidos.

## Segurança/precisão
- o gráfico usa somente métricas previamente medidas;
- cancelamento não encerra o processo do Ollama; interrompe a requisição do benchmark;
- nenhuma métrica de tokens/s é inventada.

## Próximo ciclo
v1.6:
- contexto/temperatura por tarefa;
- limites de geração por tarefa;
- fallback Local → API;
- orçamento opcional para APIs pagas;
- política de privacidade por tarefa;
- auditoria das chamadas de IA.
