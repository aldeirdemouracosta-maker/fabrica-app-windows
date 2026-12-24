---
name: auditar-seguranca
description: Procura problemas de segurança no projeto - senhas e chaves no código, injeção de SQL/comandos, caminhos de arquivo sem validação, dependências vulneráveis - e corrige os mais graves. Use quando pedirem segurança, auditoria ou "isso é seguro?".
---
# Auditar segurança

1. Segredos: use search por `password`, `senha`, `secret`, `token`, `api_key`, `BEGIN PRIVATE KEY`. Segredo no código deve ir para variável de ambiente ou arquivo fora do git.
2. Injeção: procure SQL montado com `+`/f-string/format, `os.system`, `subprocess(..., shell=True)`, `eval`, `exec`, `innerHTML` com dados do usuário.
3. Arquivos: caminhos vindos do usuário precisam de validação (sem `..`); extração de zip/tar sem checar caminho é perigosa.
4. Dependências: se houver internet e aprovação, rode `pip-audit`, `npm audit` ou `govulncheck` com run_command.
5. Corrija o que for grave com mudanças pequenas e rode run_gates. No finish, liste o que corrigiu e o que ficou para o usuário decidir.
6. Se a ferramenta `Strix.auditar_seguranca` estiver ligada, ela testa o programa rodando de verdade (mais profundo que a leitura do código). Para auditar E corrigir com conferência depois, siga a skill `corrigir-seguranca`.
