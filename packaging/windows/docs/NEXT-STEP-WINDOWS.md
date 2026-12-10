# Próximo passo — validação real no Windows

A fase principal de desenvolvimento terminou. Agora execute o pacote em Windows real.

## Validação em um clique

Dê dois cliques em:

`VALIDAR_WINDOWS.bat`

O script coleta Windows, CPU, RAM, GPU, Python, pytest, smoke test, Job Objects,
Ollama, LM Studio, llama.cpp e Vulkan.

Ao final, gera automaticamente:

`validation\reports\AAAAmmdd-HHMMSS.zip`

Envie esse ZIP ao ChatGPT para análise e correções específicas da sua máquina.

## Validar e gerar EXE

`VALIDAR_E_GERAR_EXE.bat`

## Validar, gerar EXE e instalador

`VALIDAR_E_GERAR_INSTALADOR.bat`

Este último requer Inno Setup 6.
