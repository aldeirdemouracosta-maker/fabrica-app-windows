# FÁBRICA - APP v0.9 — Descoberta e Roteamento de Modelos

## Implementado
- descoberta automática de modelos no Ollama;
- descoberta de modelos em endpoints OpenAI-compatible;
- botão `Descobrir modelos` na tela IA/APIs;
- roteamento por tarefa;
- perfis/modelos diferentes para:
  - Chat geral;
  - Código;
  - Análise;
  - Interface/UI;
  - Correção;
  - Tarefas leves;
- AIRouter resolve perfil+modelo por tarefa;
- Agente de Engenharia usa `analysis` e `fix`;
- Explicar código usa `code`;
- chat comum usa `chat`;
- botão `Modelos por tarefa` na barra superior.

## Exemplo
- Chat: Qwen 0.8B local
- Código: Qwen Coder local
- Análise: modelo maior por API
- UI: modelo visual ou geral via API
- Correção: coder local/API
- Leve: micro-modelo local

## Próximo passo sugerido
v1.0 alpha:
- múltiplas abas do editor;
- integração de erros dos Gates com arquivo/linha;
- histórico visual de checkpoints;
- instalador/EXE;
- primeira build utilizável no Windows.
