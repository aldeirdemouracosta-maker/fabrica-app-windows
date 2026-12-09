---
name: criar-skill
description: Cria uma nova skill (pasta com SKILL.md) em .agents/skills do projeto, a partir de um processo que o usuário descreveu ou que acabou de ser feito. Use quando pedirem "crie uma skill", "guarde este processo" ou "ensine a fazer isso sempre".
---
# Criar uma skill

1. Escolha um nome curto em minúsculas com hífens (ex.: `publicar-versao`).
2. Crie `.agents/skills/<nome>/SKILL.md` com write_file, neste formato:

```
---
name: <nome>
description: <o que faz e QUANDO usar, em uma ou duas frases>
---
# <Título>

1. passo
2. passo
```

3. Os passos devem ser concretos (arquivos, comandos, como conferir que deu certo).
4. Se precisar de scripts, coloque em `.agents/skills/<nome>/scripts/` e cite no SKILL.md.
5. No finish, diga como chamar: `/<nome> pedido`.
