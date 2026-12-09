---
name: fontes-oficiais
description: Antes de usar uma função, API ou configuração de uma biblioteca/framework que você não tem certeza, procura a forma correta em vez de chutar pelo que "parece familiar" - evita código que compila mas usa a API errada ou de uma versão antiga. Use quando o projeto depender de uma biblioteca específica (framework web, SDK de nuvem, driver) e o comportamento certo importar.
---
# Trabalhar com fontes oficiais

1. Antes de chamar algo de uma biblioteca que você não tem certeza (nome do método, formato dos parâmetros, versão), confira: o `go.mod`/`package.json`/`requirements.txt` do projeto (qual versão está instalada), os arquivos já existentes que usam a mesma biblioteca (copie o padrão de lá) e, com `run_command`, a documentação instalada localmente (`go doc pacote.Funcao`, `pip show`, `npm ls`) quando servir.
2. Se nada disso resolver e houver permissão para rodar comandos, é aceitável abrir a documentação oficial só para conferir a assinatura certa — não para copiar exemplos inteiros sem adaptar ao projeto.
3. Nunca invente um parâmetro, método ou variável de ambiente só porque "parece que deveria existir". Se não tiver certeza, diga isso no finish em vez de deixar um código que parece certo mas não funciona.
4. Depois de usar algo novo, rode run_gates: erro de compilação/import é o primeiro sinal de que o nome ou a versão estão errados.
