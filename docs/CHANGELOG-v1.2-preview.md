# FÁBRICA - APP v1.2 Preview — Onboarding e Diagnóstico Windows

## Implementado
- assistente de primeira inicialização;
- diagnóstico de SO, arquitetura, CPU, RAM e Python;
- descoberta de GPU;
- detecção de Vulkan;
- descoberta de:
  - Ollama;
  - LM Studio CLI;
  - llama.cpp server;
  - Git;
  - Node.js;
  - Python;
- recomendação automática de backend local;
- seleção do perfil inicial de IA;
- teste de conexão durante onboarding;
- botão `Sistema` na barra superior;
- tela de diagnóstico reexecutável;
- estado persistente para não repetir onboarding.

## Comportamento
A primeira execução mostra um assistente simples:
1. boas-vindas;
2. diagnóstico;
3. escolha do backend/perfil;
4. conclusão.

Nenhuma API Key é exigida. O usuário pode continuar 100% local.

## Próximo ciclo
v1.3:
- benchmark local leve;
- estimativa de RAM/VRAM por modelo;
- indicação de modelo recomendado por hardware;
- detecção automática de modelos Ollama já baixados;
- perfil “modo econômico” para máquinas antigas.
