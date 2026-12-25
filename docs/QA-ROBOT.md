# Robô de QA

`packaging/windows/validation/qa_robot.py` roda cenários reais do app contra 16 projetos genéricos descartáveis
(`packaging/windows/validation/sample_projects.py`: Python, Node, Rust, Go, Java, C/CMake, .NET, site estático, nomes Unicode,
arquivos grandes/binários, projeto vazio, segredo no código) e 4 ZIPs. Sem rede e sem IA real (IA roteirizada).

Cenários por projeto: abrir + detectar stack + checkpoint; montar contexto; propor→diff→aplicar→rollback;
ids de transação distintos; recusa de caminhos hostis; recusa de saída inválida da IA; gates.
ZIPs: válido, Zip Slip, caminho absoluto, 64 MiB de zeros.

```bash
python packaging/windows/validation/qa_robot.py --out relatorio.json
```

Status: PASS, FAIL/ERROR (código de saída 1) e GAP (lacuna conhecida, não falha a execução).
`tests/test_qa_robot.py` roda um subconjunto e o fluxo ponta a ponta na janela (Qt offscreen:
abrir projeto → analisar → proposta/DIFF → aplicar → rollback → gates).
No Linux sem tela instale `libegl1 libgl1 libxkbcommon0 libfontconfig1 libdbus-1-3`.

## Segredos no código
O gate `security_check` também varre os arquivos de texto (até 512 KiB) atrás de chaves/tokens literais
(`app/gates/secret_scan.py`): prefixos conhecidos (OpenAI, AWS, GitHub, Google, Slack, Stripe, JWT, chave privada)
e valores literais em campos como `api_key`, `token`, `password`. Reporta só arquivo, linha e tipo, nunca o valor.
Ignora placeholders e leituras de ambiente; `.env.example`/`.sample`/`.template` não são varridos.
Falso positivo: acrescente `fabrica:allow-secret` num comentário da mesma linha.
