# Prompt para continuação no Codex

Você está implementando o FÁBRICA - APP Windows, um aplicativo local de engenharia de software assistida por IA.

Use `docs/mockup_reference.png` como referência visual e preserve a arquitetura modular.

Regras:
1. Não reescreva o projeto do zero.
2. Faça alterações incrementais.
3. Preserve Windows 10/11 x64.
4. PySide6 é a UI principal.
5. Ollama em 127.0.0.1:11434 é o provider inicial.
6. Prepare suporte futuro a llama.cpp por endpoint OpenAI-compatible.
7. Toda alteração de projeto feita por IA exige checkpoint e diff.
8. ZIP importado deve ser protegido contra Zip Slip.
9. Processos devem ser assíncronos e canceláveis.
10. Rede desativada no sandbox por padrão.
11. Nunca invente PASS: gates devem refletir testes reais.
12. A interface deve continuar simples apesar do visual premium.

Próxima tarefa: implementar a Fase 1.
- Importar ZIP com extração segura.
- Abrir diretório.
- Detectar tipo do projeto.
- Popular o Explorer com arquivos reais.
- Identificar manifests principais.
- Mostrar caminho, stack e estado.
- Criar checkpoint inicial em `.fabrica/checkpoints/`.
- Criar testes.
- Atualizar README.
- Executar testes e `git diff --check`.

Ao final, relate arquivos alterados, testes, limitações e próximo passo.
