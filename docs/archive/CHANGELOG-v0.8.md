# FÁBRICA - APP v0.8 — IA Local ou API com chave

## Implementado
- Gerenciador de perfis de IA.
- Seleção entre IA local e API externa.
- Ollama local.
- LM Studio local via API compatível com OpenAI.
- llama.cpp local via API compatível com OpenAI.
- perfil genérico de API com chave.
- endpoint e modelo editáveis.
- botão Testar conexão.
- perfil ativo visível na barra superior.
- AIRouter unifica todos os acessos da aplicação.
- API Key não é salva no JSON.
- segredo armazenado via `keyring`.
- no Windows, o backend padrão do keyring usa o Windows Credential Manager.

## Fluxo
IA / APIs → escolher perfil → endpoint → modelo → opcionalmente chave → testar → definir como ativo.

## Segurança
`config/ai_profiles.json` contém somente metadados do perfil.
A chave fica no cofre de credenciais do sistema operacional.

## Próximo passo
v0.9:
- descoberta automática de modelos em Ollama / LM Studio;
- lista de modelos disponíveis;
- fallback automático Local → API;
- roteamento por tarefa;
- limites de custo/tokens para APIs externas.
