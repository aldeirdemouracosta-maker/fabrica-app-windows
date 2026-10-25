---
name: refatorar
description: Melhora a organização do código sem mudar o comportamento - separa funções grandes, remove duplicação, dá nomes claros - sempre com os testes passando antes e depois. Use quando pedirem para refatorar, organizar ou limpar o código.
---
# Refatorar com segurança

1. Rode run_gates ANTES. Se não houver testes cobrindo o trecho, escreva testes mínimos primeiro (veja a skill escrever-testes).
2. Mude em passos pequenos: uma extração ou renomeação por vez, rodando run_gates a cada passo.
3. Não altere o que o programa faz, a interface pública nem os formatos de arquivo, a menos que o pedido diga.
4. Ao renomear, use search para achar todos os usos.
5. No finish, resuma o que mudou na estrutura.
