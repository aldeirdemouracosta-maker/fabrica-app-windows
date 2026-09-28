# FÁBRICA - APP v1.3 Preview — Hardware Intelligence

## Implementado
- inventário automático de modelos Ollama instalados;
- leitura do tamanho dos modelos;
- estimativa conservadora de RAM/VRAM;
- classificação:
  - EXCELLENT
  - GOOD
  - TIGHT
  - TOO_LARGE
  - UNKNOWN
- recomendações separadas para:
  - chat;
  - código;
  - análise;
  - UI;
  - correção;
  - tarefas leves;
- preferência por modelos `coder` em programação;
- preferência por micro-modelos em tarefas leves;
- botão `Hardware IA`;
- aplicação automática das recomendações ao roteamento;
- benchmark offline curto de CPU/hash e cópia de memória.

## Limite importante
O benchmark desta versão NÃO mede tokens por segundo.
As estimativas de memória são heurísticas conservadoras e não substituem teste real do modelo.

## Próximo ciclo
v1.4:
- benchmark real de inferência por modelo local;
- medição de tempo até primeiro token e tokens/s;
- cache de resultados;
- escolha automática baseada em desempenho real + memória;
- modo Econômico / Equilibrado / Máximo.
