---
name: arquitetura
description: Para pedidos que mexem em mais de um arquivo ou criam algo novo (uma função que cresceu demais, uma camada repetida em vários lugares, um módulo novo) - decide onde a lógica deve morar antes de espalhar código, em vez de colar a mudança no primeiro arquivo que aparece. Use quando o pedido for "organize", "crie um módulo para X" ou quando um arquivo já tiver crescido demais.
---
# Decidir onde o código mora

1. Antes de criar um arquivo/módulo novo, veja no mapa do código se já existe algo parecido (mesmo nome, mesma responsabilidade) — é mais barato estender do que duplicar.
2. Separe por responsabilidade, não por tipo de arquivo: uma pasta/módulo por assunto (ex.: "pagamentos"), não uma pasta "utils" que vira depósito de tudo.
3. Lógica que várias partes do código repetem vira uma função ou módulo só, chamado dos dois lugares — não copie e cole.
4. Para decidir se algo é "interno" (só usado ali) ou "compartilhado" (outros módulos dependem), procure com `search` quem mais usaria antes de expor a função/tipo.
5. Mudanças de estrutura grandes: faça aos poucos, rodando run_gates a cada passo (veja a skill refatorar). Não misture reorganizar com adicionar funcionalidade no mesmo passo — fica difícil saber qual mudança quebrou o quê.
