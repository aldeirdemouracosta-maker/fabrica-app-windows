# Plano de implementação

## Fase 0 — concluída
- Shell PySide6 real.
- Layout inspirado no mockup aprovado.
- Estados básicos de botões.
- Telemetria CPU/RAM.
- Health-check Ollama.
- Chat local mínimo.
- Explorer, terminal e painéis de gates como base.
- Estrutura modular.

## Fase 1 — projeto/workspace
- Importar ZIP com proteção contra Zip Slip.
- Abrir diretório.
- Detectar stack.
- Popular Explorer real.
- Ler manifests.
- Checkpoint inicial.

## Fase 2 — Agente IA
- Context builder.
- Seleção de arquivos relevantes.
- Diff explícito.
- Aprovação antes de alterações destrutivas.
- Ollama + llama.cpp.

## Fase 3 — Editor e terminal
- Syntax highlighting.
- Busca global.
- PowerShell embutido.
- Execução assíncrona.
- Cancelamento.

## Fase 4 — Gates
- compile/lint/test.
- segurança.
- dependências.
- comparação visual.
- score explicável.

## Fase 5 — Sandbox
- isolamento por diretório/processo.
- sem rede por padrão.
- limites de tempo e memória.
- bloqueio de escrita fora do projeto.

## Fase 6 — Build/Release
- PyInstaller/Nuitka.
- ZIP portátil.
- checksum SHA-256.
- manifesto de release.

## Fase 7 — Visual Lab
- referência visual.
- screenshot da aplicação.
- comparação perceptual.
- relatório visual.
- correção iterativa.

## Regra central
Nenhuma IA deve sobrescrever arquivos do projeto sem checkpoint, diff, validação e rollback.
