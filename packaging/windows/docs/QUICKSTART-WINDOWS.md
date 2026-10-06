# FÁBRICA - APP 2.0.2 — Quick Start Windows

## Opção 1 — preparar dependências

Dê dois cliques:

`INSTALAR_DEPENDENCIAS.bat`

O script:
1. verifica Python;
2. cria `.venv`;
3. atualiza `pip`;
4. instala `requirements.txt`;
5. instala `pytest` e `pyinstaller`;
6. valida imports;
7. executa `validate_windows.py`;
8. executa os testes.

## Opção 2 — preparar e gerar EXE

`PREPARAR_E_GERAR_EXE.bat`

## Opção 3 — preparar, gerar EXE e instalador

`PREPARAR_E_GERAR_INSTALADOR.bat`

Requer Inno Setup 6.

## Se der erro

Execute:

`COLETAR_AMBIENTE_WINDOWS.bat`

e também:

`VALIDAR_WINDOWS.bat`

Depois envie:
- `validation\environment.txt`
- o ZIP em `validation\reports\...zip`

Assim a correção pode ser feita com base na máquina real.
