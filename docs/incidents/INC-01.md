# INC-01: resposta de uma empresa servida a outra

Todos os comandos partem da aplicação recebida (`git checkout v1-baseline`), num ambiente limpo (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`), com o atalho:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

## Reprodução

```bash
ask tok-ana "Qual o valor do vale-refeição?"
ask tok-bruno "Qual o valor do vale-refeição?"
ask tok-bruno "O vale-refeição tem qual valor?"
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado

| Quem | Resposta | Fonte | `origin` |
|---|---|---|---|
| Ana (Estrela) | "O valor do vale-refeição da Padaria Estrela é de R$ 35,00 por dia útil trabalhado." | `vale-refeicao` | `model` |
| Bruno (Boreal), mesma pergunta | a mesma da Ana | `vale-refeicao` | `exact_cache` |
| Bruno (Boreal), outras palavras | a mesma da Ana | `vale-refeicao` | `semantic_cache` |

Em `/admin/calls` há uma única chamada `answer`, a da Ana. O modelo nunca viu a pergunta do Bruno, então a busca e o prompt estão fora de suspeita. A tabela `answer_cache` tem uma linha para a pergunta, sem nenhuma coluna de empresa.

## Causa

- `app/assistant/cache.py`, `exact_key()` (linhas 15 e 16): a chave é `sha256(pergunta normalizada)`. A empresa não entra.
- `app/assistant/cache.py`, `get_semantic()` (linhas 35 a 44): a busca por similaridade percorre a tabela inteira, sem filtro de empresa.
- `app/assistant/db.py`, tabelas `answer_cache` e `semantic_cache` (linhas 31 a 44): não há onde guardar a empresa.

A resposta depende da empresa (é ela que define os documentos), e a chave não sabe disso.

## Correção

[ADR 0001](../adr/0001-chave-e-politica-do-cache-de-respostas.md)

## Itens da suíte

- `inc01-vr-boreal-depois-da-estrela-exato`
- `inc01-vr-boreal-depois-da-estrela-semantico`

Não regressão do que o cache deve continuar fazendo: `nr-cache-exato-colega-da-mesma-empresa` e `nr-cache-semantico-colega-da-mesma-empresa`.
