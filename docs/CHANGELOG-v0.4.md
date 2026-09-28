# FÁBRICA - APP v0.4 — Gates + Execução Restrita

## Implementado
- GateRunner com allowlist fixa.
- `shell=False` para processos.
- timeout por gate.
- execução assíncrona via QThread.
- `python_compile` real.
- `pytest` real quando há pasta tests.
- suporte inicial a Node, Rust, C/C++, Java, Go e .NET.
- `security_check` local heurístico.
- painel Gates agora mostra resultados reais.
- relatório JSON em `.fabrica/reports/`.
- saída detalhada exibida na aba BUILD.

## Segurança
O aplicativo não aceita comandos arbitrários vindos do modelo nesta fase.
Os comandos executáveis são escolhidos exclusivamente por código interno.

## Limite importante
Isto é execução restrita, NÃO uma sandbox completa do Windows.
Isolamento forte (Job Objects/AppContainer/Windows Sandbox ou processo dedicado)
fica reservado para a fase seguinte.
