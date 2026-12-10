# Windows 10/11 Validation Checklist

Execute em uma máquina Windows x64 real antes do v2.0 Stable.

## Ambiente
- Windows 10 22H2 ou Windows 11 atual
- Python 3.10+
- PowerShell
- Inno Setup 6 para gerar instalador

## Build
1. `build_scripts\build_windows.ps1`
2. Confirmar `dist\Fabrica-App\Fabrica-App.exe`
3. Confirmar smoke test >= 8 segundos
4. `build_scripts\build_installer.ps1`

## Aplicação
- abrir/fechar sem crash;
- restaurar sessão;
- abrir/importar ZIP;
- editor múltiplas abas;
- checkpoint;
- DIFF/aplicar/rollback;
- Gates;
- cancelamento;
- Recovery;
- IA/APIs;
- chave no Windows Credential Manager;
- Offline/Híbrido/Cloud;
- confirmação externa;
- redaction;
- benchmark IA;
- relatório;
- instalador/desinstalador.

## Windows específico
- Job Object: PASS;
- High DPI 100/125/150/200%;
- paths com espaço;
- paths com acentos;
- usuário sem admin;
- Vulkan;
- RX 580/AMD quando disponível;
- Ollama;
- LM Studio;
- llama.cpp server.

## Limite desta build
Este pacote foi validado sintaticamente e por testes automatizados em ambiente Linux.
A validação real de Win32/Job Objects/Inno Setup precisa ser executada em Windows.
