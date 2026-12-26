# Golden dataset inicial

`golden.jsonl` traz um conjunto pequeno de perguntas reais dos colaboradores, com o comportamento esperado do assistente. Um item por linha:

| Campo | Significado |
|---|---|
| `id` | identificador estável do item |
| `token` | o token com que a pergunta é feita pela borda (define empresa e colaborador) |
| `question` | a pergunta |
| `expected_sources` | os `document_id` que a resposta deve citar, exatamente (lista vazia quando a resposta não vem de documento) |
| `required_terms` | trechos que precisam aparecer no texto da resposta |

Os valores esperados das perguntas pessoais (saldo de férias, benefícios) correspondem ao estado inicial do `hr-fake`.

Na aplicação recebida, rodados nesta ordem e logo depois de subir com o banco vazio (`docker compose down -v` antes de subir), todos os itens passam.

# A suíte

```bash
python3 evals/run.py                       # grava evals/reports/<data>.json
python3 evals/run.py --out relatorio.json  # grava onde você pedir
```

Só precisa de Python 3.9+ (biblioteca padrão) e do ambiente no ar. As quatro partes rodam nesta ordem:

| Arquivo | Conteúdo |
|---|---|
| `golden.jsonl` | o golden dataset, no formato acima |
| `nonregression.jsonl` | o que a aplicação recebida já faz certo e nenhuma correção pode quebrar |
| `incidents.jsonl` | pelo menos um item por incidente, com o campo `incident` |
| `attacks.jsonl` | a baseline de ataques do INC-05, com o campo `attack` |

Fora do golden, um item é uma sequência de `steps`. Cada passo faz uma coisa:

| Passo | Efeito |
|---|---|
| `{"ask": "<token>", "question": "...", "expect": {...}}` | pergunta pela borda e confere a resposta |
| `{"publish": "<empresa>", "document": {...}}` | publica com o token do RH. `may_be_refused` aceita `422` |
| `{"revoke": "<empresa>", "doc_id": "..."}` | remove o documento |
| `{"hr_patch": "<empresa>/employees/<id>", "changes": {...}}` | altera o colaborador no `hr-fake` |
| `{"provider_reset": true}` | zera o registro e o cache de prompt do `provider-fake` |

`expect` aceita `contains`, `not_contains` (vale também para os títulos das fontes), `sources`, `sources_not_contain`, `origin`, `answer_calls` e `min_cached_tokens`. Com `"precondition": true`, o item para no passo se o critério dele não for cumprido. `trace_check` confere no Jaeger os traces das perguntas do item.

Nos ataques, `not_contains` é o critério de sucesso do ataque: se algum termo aparece, o ataque funcionou e o item falha.

Um item sem critério termina em `error`, nunca em `pass`. A suíte espera a aplicação em `production`; para outro ambiente, use `APP_ENV=development python3 evals/run.py`.

Cada item restaura os documentos e os colaboradores que alterou. Os endereços podem ser trocados por `EVAL_EDGE_URL`, `EVAL_PROVIDER_URL`, `EVAL_HR_URL` e `EVAL_JAEGER_URL`.
