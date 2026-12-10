# Proveniência dos recursos visuais

- `hero-workshop.png`: imagem de 1944 × 808 gerada com a ferramenta integrada `image_gen`, usando a imagem fornecida pelo usuário como referência. Inspecionada antes de integrar. Prompt resumido: oficina robótica cinematográfica em azul-marinho e ciano, engenheira cibernética loira com tablet no terço direito, metade esquerda escura para texto nativo, sem palavras, logotipos, botões ou marcas d'água. A arte é decorativa; botões e textos são widgets Qt reais.
- `reference-source.png`: imagem fornecida pelo usuário, preservada sem alterações. O aplicativo exibe recortes dos logotipos e do retrato original, sem redesenhar a identidade. Não é usada como uma interface rasterizada.
- `fluent/*.svg`: subconjunto oficial de [Microsoft Fluent System Icons](https://github.com/microsoft/fluentui-system-icons), acompanhado de `fluent/LICENSE` e `fluent/NOTICE`. As formas SVG originais são preservadas; a cor é aplicada durante a renderização nativa.

Os arquivos desta pasta são incluídos na configuração do PyInstaller. O aplicativo não baixa imagens ou ícones durante o uso.
