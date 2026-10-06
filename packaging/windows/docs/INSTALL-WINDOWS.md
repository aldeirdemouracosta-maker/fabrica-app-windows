# FÁBRICA - APP 2.0 — Instalação no Windows

## Requisitos recomendados
- Windows 10 ou Windows 11 x64
- Python 3.10+ para build a partir do código-fonte
- PowerShell
- Inno Setup 6 para gerar o instalador
- Ollama, LM Studio ou llama.cpp se desejar IA local

## Validação do ambiente

```powershell
python validate_windows.py
```

O validador verifica:
- Python;
- estrutura do projeto;
- PyInstaller;
- Inno Setup;
- Ollama;
- LM Studio CLI;
- llama.cpp server;
- Vulkan;
- Windows Job Objects.

## Gerar aplicativo

```powershell
build_scripts\build_windows.ps1
```

Saída esperada:

```text
dist\Fabrica-App\Fabrica-App.exe
```

## Gerar instalador

```powershell
build_scripts\build_installer.ps1
```

Saída esperada:

```text
installer\output\Fabrica-App-Setup-2.0.0.exe
```

## Observação importante
O código-fonte e a suíte automatizada foram validados antes do release.
Recursos específicos Win32, como Job Objects, Inno Setup, DPI e smoke test do EXE,
precisam ser executados em Windows real.
