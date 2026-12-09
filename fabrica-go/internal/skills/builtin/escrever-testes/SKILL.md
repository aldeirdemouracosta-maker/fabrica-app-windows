---
name: escrever-testes
description: Escreve testes automatizados para funções e módulos do projeto, no framework que o projeto já usa (pytest, go test, jest/vitest, cargo test…). Use quando pedirem testes, cobertura ou "garanta que funciona".
---
# Escrever testes

1. Veja como o projeto já testa: procure a pasta `tests/`, arquivos `*_test.*`, `test_*.py`, `*.spec.*` e o framework no `package.json`, `pyproject.toml`, `go.mod` ou `Cargo.toml`. Siga o mesmo estilo.
2. Para cada função importante: um teste do caso normal, um de borda (vazio, zero, limite) e um de erro esperado.
3. Testes devem ser rápidos, sem rede e sem depender da ordem. Use arquivos temporários quando precisar de disco.
4. Rode run_gates. Se um teste falhar porque o CÓDIGO está errado, corrija o código; nunca enfraqueça o teste para passar.
5. No finish, diga quantos testes criou e o que cobrem.
