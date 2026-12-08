# Skills de referência e memória local do agente

## Skills
Pasta `knowledge/skills/<nome>/SKILL.md`. Seis skills de
[Claude-BugHunter](https://github.com/elementalsouls/Claude-BugHunter) (MIT / CC BY 4.0, ver `knowledge/skills/NOTICE.md`):
sqli, ssti, deserialization, source-leak, jwt-crypto, lfi.

Quando o pedido menciona o tema (ex.: "query SQL"), até 2 skills entram no prompt, cada uma truncada em 5000
caracteres, com aviso de uso defensivo (revisar o código do próprio projeto). Sem correspondência, nada é injetado.
Desligar: `FABRICA_AGENT_SKILLS=0`. Para adicionar outra, crie `knowledge/skills/<nome>/SKILL.md` com
frontmatter `name`/`description` e inclua palavras-chave em `app/skills/library.py::KEYWORDS`.

## Memória local
Desligada por padrão. Ligar: `FABRICA_AGENT_MEMORY=1`. Grava notas curtas (decisões das propostas) em
`<projeto>/.fabrica/memory/notes.jsonl`, com segredos removidos, e recupera as relevantes por palavras-chave.
Sem rede e sem telemetria. Apagar: remover o arquivo. Ideia inspirada no claude-mem; implementação própria.
