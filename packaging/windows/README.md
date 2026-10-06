# Empacotamento para Windows

Tudo que é específico do Windows (scripts `.bat`/PowerShell, PyInstaller,
instalador Inno Setup, validação e pacote de suporte) fica nesta pasta.
O app em si (`app/`, `run.py`) é multiplataforma; o alvo principal é Linux.

**Situação:** os caminhos foram ajustados ao mover os arquivos para cá
(2026-10-06), mas os scripts `.bat`/`.ps1` e o instalador ainda não foram
reexecutados num Windows real. O `Fabrica-App.spec` foi verificado com
PyInstaller no Linux.

Uso (no Windows, com duplo clique nesta pasta):

| Arquivo | O que faz |
|---|---|
| `INSTALAR_DEPENDENCIAS.bat` | cria `.venv` na raiz do repositório e instala dependências |
| `PREPARAR_E_GERAR_EXE.bat` | idem + gera `dist\Fabrica-App\Fabrica-App.exe` (na raiz) |
| `PREPARAR_E_GERAR_INSTALADOR.bat` | idem + instalador (requer Inno Setup 6) |
| `VALIDAR_WINDOWS.bat` | coleta ambiente e roda validações → `validation\reports\` |
| `GERAR_PACOTE_SUPORTE.bat` | gera `Fabrica-App-Support.zip` na raiz |

Documentação antiga do Windows: `docs/`.
