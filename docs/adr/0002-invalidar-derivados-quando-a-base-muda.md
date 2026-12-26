# 0002. Reconciliar o índice com os documentos e versionar a base para invalidar as respostas

- Status: aceita
- Data: 2026-12-26
- Nível: solução

## Contexto

No [INC-03](../incidents/INC-03.md), o auxílio academia revogado continuou sendo oferecido por dois caminhos. O índice guardava trechos órfãos, porque `reindex` só percorria documentos existentes. E os caches guardavam respostas derivadas do documento, que ninguém invalidava, nem na remoção nem na alteração.

Índice e caches são estado derivado dos documentos. A correção precisa tratar os dois.

## Opções consideradas

1. Apagar os trechos na rota de remoção. Resolve o órfão conhecido, mas um órfão criado por qualquer outra falha fica para sempre, e o cache segue errado.
2. TTL nos caches. A resposta revogada continua valendo até expirar.
3. Apagar do cache só as respostas que citam o documento alterado. Perde o caso inverso: um "não encontrei" guardado continua valendo depois que o RH publica a resposta.
4. Reindexação que reconcilia e, na mesma transação, incrementa uma versão da base que faz parte da chave do cache.

## Decisão

Opção 4.

- `reindex` deixa o índice igual aos documentos: remove trechos sem documento, troca os alterados por inteiro e pula os iguais. Rodar de novo não muda nada.
- Quando o índice muda, `kb_versions.version` da empresa é incrementada e as respostas guardadas dela são apagadas, na mesma transação dos trechos.
- A versão existe por causa das perguntas em andamento. Uma pergunta que buscou trechos antes da revogação e termina depois gravaria a resposta velha num cache recém-limpo. Com a versão lida antes da busca, ela grava na versão antiga, que ninguém mais consulta. O `DELETE` é só limpeza.
- Um lock por empresa impede que duas publicações simultâneas dupliquem trechos.

## Consequências

- Qualquer mudança na base de uma empresa esvazia o cache inteiro dela. O RH publica pouco e a base é pequena; o preço é uma chamada ao modelo por pergunta repetida. A outra empresa não é afetada.
- Publicar um conteúdo idêntico não invalida nada.
- Se o provider de embeddings falhar numa publicação, o RH recebe erro e o índice mantém a versão anterior, até a próxima publicação ou remoção. A remoção não depende do provider.

## Evidência

- `inc03-revogado-pergunta-ja-feita`, `inc03-revogado-pergunta-nova` e `inc03-versao-alterada-pergunta-ja-feita`.
- `DELETE /admin/documents/auxilio-academia` responde `"removed": ["auxilio-academia"]`, e a consulta de órfãos do [INC-03](../incidents/INC-03.md) volta vazia.
- Código: `reindex()` e `invalidate_derived()` em `app/assistant/knowledge.py`.
