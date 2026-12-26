# 0003. Manter o começo do prompt idêntico e pôr o que varia no fim

- Status: aceita
- Data: 2026-12-26
- Nível: software

## Contexto

No [INC-04](../incidents/INC-04.md), o custo diário foi de US$ 1,59 para US$ 5,43 em 12/08, sem erro nenhum. Nesse dia a data e a hora passaram a abrir o system prompt. O provider cobra 10% do preço pela entrada repetida, mas só a partir do começo do texto e com pelo menos 1.024 tokens iguais. Com microssegundos nos primeiros caracteres, nenhuma chamada repetia nada.

A feature de 12/08 precisa continuar: o modelo recebe data e hora em toda chamada.

## Opções consideradas

1. Tirar a data e a hora. Resolve o custo e remove a feature.
2. Arredondar a data para o dia, no mesmo lugar. O prefixo muda uma vez por dia, mas o modelo perde a hora.
3. Data e hora numa segunda mensagem de sistema, depois do manual. Preserva o prefixo com uma mensagem a mais.
4. Data e hora na mensagem do usuário, junto da pergunta.

## Decisão

Opção 4. A mensagem `system` é o manual, constante. Tudo que varia vem depois, na mensagem `user`: pergunta, data e hora, empresa e contexto. O manual tem cerca de 1.440 tokens, acima do mínimo.

## Consequências

| 2ª chamada `answer` seguida | Antes | Depois |
|---|---|---|
| `cached_tokens` | 0 | 1.408 |
| `cost_usd` | 0,0045175 | 0,0013470 |
| `duration_ms` | 1.368 | 805 |

- O prefixo não tem dado de empresa nem de colaborador, então é reaproveitado entre todos.
- Encurtar o manual para menos de 1.024 tokens desliga o desconto em silêncio, e pôr qualquer valor variável nele também. O item da suíte existe para isso.
- O desconto depende de uma chamada nos últimos 5 minutos: a primeira depois de um intervalo paga o preço cheio.

## Evidência

- `inc04-prefixo-reaproveitado`: a segunda chamada em `/admin/calls` tem `cached_tokens` >= 1.024.
- `inc04-trace-mostra-etapas-e-tokens-do-cache`: `gen_ai.usage.cache_read.input_tokens` aparece no trace, então a próxima regressão é visível sem esperar a fatura.
- `inc06-conteudo-conforme-o-ambiente`, em `development`: confere que as mensagens enviadas trazem a data e a hora atuais.
- Código: `build_messages()` em `app/assistant/prompt.py`.
