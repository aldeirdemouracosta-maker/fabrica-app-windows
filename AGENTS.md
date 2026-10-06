# AGENTS.md — regras para agentes de IA neste repositório

Fábrica App: IDE desktop (Python 3.10+ / PySide6) de engenharia de software
assistida por IA local (Ollama por padrão).

## Como rodar
```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
pytest -q            # deve passar 100%
python run.py        # abre a interface
```
Sem tela (CI/container): `QT_QPA_PLATFORM=offscreen`.
Instalação para o usuário (Ubuntu): `packaging/linux/install.sh` (comando `fabrica` + atalho no menu).

## Regras do produto (não negociáveis)
1. Nenhuma alteração da IA em um projeto sem diff visível, confirmação do usuário e rollback.
2. Nunca mostrar PASS, pontuação ou status que não venha de execução real.
3. Gates executam somente comandos definidos pelo app (`shell=False`, timeout, cópia temporária).
4. Chamadas de IA externas respeitam o modo de privacidade e passam por redação de segredos.
5. ZIP importado é sempre validado contra Zip Slip e limites de tamanho.

## Agente (app/agent/session.py)
- Ciclo planejar → agir → observar; o modelo responde um JSON por passo (AGENT_SCHEMA).
- Ferramentas: list_files, read_file, search, edit_file, write_file, run_gates, finish.
- Edições ficam no Overlay (memória) até o usuário aplicar o DIFF; sem comandos livres.

## Regras de trabalho
- Mudanças pequenas e incrementais; não reescrever módulos do zero.
- Funcionalidade e simplicidade acima de estética.
- Todo comportamento novo ou corrigido ganha teste em `tests/`.
- Rodar `pytest -q` antes de cada commit.
- Estado de execução (configs geradas, logs, workspace) nunca é versionado.
- Plano e progresso: `docs/ROADMAP.md`. Histórico antigo: `docs/archive/`.
- Alvo principal: Linux. Código específico de Windows fica em `packaging/windows/`.
- Configurações/logs do usuário: `~/.config/fabrica` e `~/.local/share/fabrica` (`app/core/paths.py`).
