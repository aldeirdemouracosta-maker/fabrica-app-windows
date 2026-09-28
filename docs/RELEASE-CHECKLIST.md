# Checklist de Release 2.0.0

## Automatizado
- [ ] Python syntax
- [ ] pytest
- [ ] validate_windows.py sem FAIL estrutural
- [ ] manifest/checksum do pacote fonte

## Windows real
- [ ] `python validate_windows.py`
- [ ] PyInstaller build
- [ ] EXE abre
- [ ] smoke test passa
- [ ] Inno Setup gera instalador
- [ ] instalar como usuário sem admin
- [ ] desinstalar corretamente
- [ ] DPI 100/125/150/200%
- [ ] path com espaço
- [ ] path com acento
- [ ] Job Objects PASS
- [ ] Ollama
- [ ] LM Studio
- [ ] llama.cpp
- [ ] Vulkan
- [ ] Recovery
- [ ] Offline/Híbrido/Cloud
- [ ] API Key no Credential Manager
- [ ] DIFF / rollback
- [ ] Gates / cancelamento
- [ ] benchmark
