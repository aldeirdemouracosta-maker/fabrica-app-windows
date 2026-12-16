# Avaliação de modelos no agente do Fábrica

Registro de um teste manual (dezembro de 2026): o agente real (`AgentSession`, modo
"corrigir até ficar verde") rodou contra modelos locais em 5 projetos pequenos com
defeitos conhecidos. Serve como ponto de partida, não como benchmark: **cada caso
rodou uma vez**, com modelos quantizados e em CPU.

## Como foi feito

- Máquina: 4 vCPU, 16 GB de RAM, sem GPU. Servidor `llama-cpp-python` 0.3.38 (API
  compatível com OpenAI, saída forçada pelo `AGENT_SCHEMA`).
- Cada projeto foi copiado para uma pasta temporária e o agente rodou com
  `green_mode=True`, até 16 passos, objetivo: "Faça todos os gates (compilação e testes)
  passarem sem remover testes".
- Depois o diff foi aplicado como o usuário faria (`ChangeTransaction`) e os gates reais
  rodaram de novo. O que conta é esse segundo resultado, não o que o agente declarou.
- Os scripts do teste não estão versionados (os projetos de exemplo contêm testes
  propositalmente quebrados e seriam coletados pelo `pytest`).

Projetos de teste:

| Projeto | Defeito |
|---|---|
| Python, lógica | `average` divide por `len+1`; `top_n` ordena ao contrário |
| Python, sintaxe | `:` faltando em um `def` e `)` faltando em um `return` |
| Go, compilação | `)` faltando num `Sprintf`; `string = len(...)` |
| Node, lógica | `<=` no laço de `total`; `isEmpty` com condição invertida |
| Rust, compilação | uso de `Vec` depois do move; `let n: i32 = "5"` |

## Resultados

| Modelo | Python lógica | Python sintaxe | Go | Node | Rust | Corrigiu |
|---|---|---|---|---|---|---|
| Devstral Small 2 24B (UD-IQ3_XXS, contexto 12k) | passou | passou | **falhou** | passou | passou | **4 de 5** |
| Qwen2.5-Coder 7B (Q4_K_M) | passou¹ | falhou | falhou | passou | passou² | 2 de 5³ |
| SWE-agent-LM 7B (i1-Q4_K_M) | falhou | falhou | falhou | falhou | falhou | 0 de 5 |

¹ Na primeira rodada, com o app original, o modelo alterou o teste em vez do código e o
`pytest` continuou falhando. O "passou" é de uma rodada posterior, depois da trava de testes,
mas o diff deixou `average` e `top_n` definidas duas vezes.
² Os gates passaram, mas o modelo apagou a linha com erro (`let n: i32 = "5"`) em vez de
corrigi-la.
³ Contando o Rust como acerto pelos gates.

Tempo por caso: Qwen 7B e SWE-agent-LM 7B, de 2 a 9 minutos; Devstral 24B, de 13 a 31
minutos.

### O que cada modelo fez

- **Devstral Small 2 24B:** diffs mínimos e corretos (só as linhas com defeito), sem tocar
  nos testes. No Rust corrigiu de verdade (`&[String]`, `&words`, `parse()`). No Go
  tentou 8 vezes editar a mesma linha e todas foram recusadas porque o trecho `old` não
  bate com o arquivo.
- **Qwen2.5-Coder 7B:** rápido, mas instável: alterou testes, colou linhas, acrescentou
  funções duplicadas e, no Rust, apagou código em vez de corrigir.
- **SWE-agent-LM 7B:** só chamava `run_gates`, sem ler nem editar nada, anexando campos
  inventados (`summary`, `note`). Foi treinado para o formato do SWE-agent e não se
  adaptou ao formato do Fábrica sem ajuste de prompt.

## Mudanças feitas no app por causa do teste

PRs #12 e #13, já na `main`:

- `edit_file` preserva a quebra de linha final quando o modelo copia `old` com `\n` e
  esquece o `\n` de `new` (antes colava a linha seguinte).
- No modo verde, testes existentes não podem ser alterados (evita verde falso).
- Ação repetida recebe um aviso antes de abortar a sessão.
- Acrescentar ao fim do arquivo (`old` vazio) é recusado se redefine função já existente.
- `run_gates` sem edição desde a última rodada devolve o resultado anterior; e entra na
  detecção de repetição ignorando os argumentos.

## Experimento descartado: edição por número de linha

Hipótese: no caso do Go o modelo erra o trecho `old`; permitir `start_line`/`end_line` e
mostrar o trecho mais parecido na mensagem de erro deveria ajudar. Protótipo no branch
`claude/prototipo-edicao-por-linha` (não mesclado).

Medido com o Qwen2.5-Coder 7B nos dois casos em que ele falhava (Go e sintaxe Python):

- **Go:** o modelo usou a edição por linha, mas repetiu a mesma edição depois que os
  números de linha já tinham mudado e substituiu a faixa 5-15 pelo arquivo inteiro,
  deixando o arquivo corrompido (`package greet` duplicado). Gates reais: FAIL.
- **Sintaxe Python:** o modelo não usou a edição por linha; a dica do trecho parecido
  não mudou o resultado. Gates reais: FAIL.

Conclusão: não ajudou e, no Go, piorou o resultado. Não foi levado para a `main`. Uma
versão futura precisaria invalidar os números de linha após cada edição (por exemplo,
exigir novo `read_file` antes de outra edição por faixa). O teste com o Devstral 24B
não foi concluído: o servidor foi encerrado duas vezes por falta de memória.

## Limites conhecidos

- Cada caso rodou **uma vez**; as diferenças entre modelos são indicativas.
- Os modelos foram quantizados para caber em 16 GB. O Devstral rodou com a quantização
  mais agressiva (UD-IQ3_XXS) e contexto de 12 mil tokens; um Q4 com mais memória pode
  se sair melhor.
- Projetos pequenos e sintéticos; nenhum repositório real grande foi testado.
- O gate de C/C++ só roda `cmake configure` e não detecta erro de compilação; o gate de
  Java só roda com `gradlew` ou `pom.xml`.
- O resumo final do agente não é conferido contra o diff (no Rust, o modelo descreveu a
  correção de forma imprecisa).
- Com `llama-cpp-python` o servidor consumiu bem mais memória que o tamanho do modelo
  (cópia reempacotada dos pesos); desligar `use_extra_bufts` reduziu de ~9 GB para
  ~5 GB em um modelo de 7B.
