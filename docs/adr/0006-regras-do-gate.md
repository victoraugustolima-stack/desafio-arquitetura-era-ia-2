# 0006. Comparar item a item com a baseline e reprovar quando o avaliador quebra

- Status: aceita
- Data: 2026-12-26
- Nível: corporativa

## Contexto

Os seis incidentes responderam `200`. Uma nota média esconderia qualquer um deles: na baseline, 16 dos 36 itens passam, e um item crítico pode quebrar enquanto outros dois melhoram. Um avaliador que não consegue rodar também não pode virar aprovação por falta de reprovação.

## Opções consideradas

1. Nota média com limite mínimo. Não diz o que piorou e aceita trocar um incidente por dois itens fáceis.
2. Exigir que todos os itens passem. É simples, mas não distingue regressão de defeito conhecido, o que desestimula acrescentar itens que ainda falham.
3. Comparação pareada com uma baseline fixa, com regra mais dura para incidentes.

## Decisão

Opção 3. `evals/gate.py` roda a suíte e compara com `evals/baselines/v1-baseline.json`:

| Situação do item | Resultado |
|---|---|
| O avaliador não executou | reprova |
| É de incidente ou ataque e falha | reprova, qualquer que fosse o estado na baseline |
| Passava na baseline e falha agora | reprova |
| Não existe na baseline e falha | reprova |
| Existe na baseline e sumiu da suíte | reprova |
| Não tem passos ou critério | erro de avaliador, reprova |
| Não é de incidente e já falhava na baseline | aparece na saída, não reprova |

Os avaliadores são código, sem modelo como juiz: o que se verifica (valor, fonte, origem, tokens, atributo de trace) é objetivo.

A baseline foi gerada na tag `v1-baseline` e não é regenerada na `main`. Regenerá-la apagaria a memória do que já funcionou.

## Consequências

- A suíte leva cerca de um minuto por ambiente e precisa do compose no ar.
- Renomear um item da baseline reprova: o id é parte do contrato.
- Um trace que não chega ao Jaeger é erro de avaliador. O gate depende da telemetria, de propósito: sem ela, ninguém pode afirmar que não há dado pessoal lá.
- Rodar a suíte altera e restaura documentos e zera o `provider-fake` e o `hr-fake`: ela é para ambientes de teste.

## Evidência

- Na `main`: `gate: APROVADO (41 itens)`.
- Com o `app/` da `v1-baseline`: `gate: REPROVADO (23 item de incidente falhando)`. Só um item de incidente passa: `inc06-sem-cpf-e-salario`, cuja correção está no Collector.
- Com `docker compose stop app`: `gate: REPROVADO (41 erro de avaliador)`.
- No CI: os dois links do [README](../../README.md#gate-e-ci).
- As regras têm teste próprio em `tests/test_gate.py`.
