# FÁBRICA - APP v1.9 RC — Windows Validation

## Implementado
- `WindowsValidator`;
- validação estrutural de Python, paths e arquivos de build;
- detecção de PyInstaller;
- detecção de Inno Setup em Windows;
- detecção de Ollama, LM Studio CLI e llama.cpp;
- detecção de Vulkan;
- teste real de criação de Windows Job Object quando rodando no Windows;
- botão `Validar Windows`;
- `validate_windows.py`;
- smoke test PowerShell do executável;
- build Windows chama validação e smoke test;
- Inno Setup exige Windows 10+;
- confirmação externa integrada também ao Agente de Engenharia estruturado.

## Status
Automated tests: executados neste ambiente.
Win32 real: ainda precisa ser validado numa máquina Windows.

## Próxima rodada
v2.0 RC/Stable:
- aplicar correções do teste real Windows;
- congelar funcionalidades;
- documentação final;
- pacote de distribuição;
- checksums;
- release notes.
