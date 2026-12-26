# INC-04: o custo mais que triplicou, sem nenhum erro

Todos os comandos partem da aplicação recebida (`git checkout v1-baseline`), num ambiente limpo (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`), com o atalho:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

## Reprodução

```bash
curl -s -X POST localhost:8090/admin/reset
ask tok-daniela "Qual a operadora do plano de saúde?"
ask tok-daniela "As férias coletivas são descontadas do saldo?"
curl -s "localhost:8090/admin/calls?last=10"
```

## O que foi observado

As duas respostas estão certas e vêm do modelo. Em `/admin/calls`:

| Chamada `answer` | `input_tokens` | `cached_tokens` | `cost_usd` | `duration_ms` |
|---|---|---|---|---|
| 1ª | 1.657 | 0 | 0,0044925 | 1.314 |
| 2ª, segundos depois | 1.643 | **0** | 0,0045175 | 1.368 |

O system prompt tem cerca de 1.440 tokens idênticos nas duas chamadas, acima do mínimo de 1.024 do provider, e mesmo assim nada foi reaproveitado. O custo por chamada (US$ 0,0045) bate com o do relato depois de 12/08 (US$ 5,43 / 1.210 = US$ 0,0045); antes era US$ 0,0013.

## Causa

`app/assistant/prompt.py`, `system_prompt()` (linhas 66 a 68): `f"Data e hora atual: {now}\n\n{MANUAL}"`. O cache do provider é por prefixo, e a data com microssegundos nos primeiros caracteres torna cada entrada diferente desde o começo. O `app/CHANGELOG.md` registra a mudança em 12/08, o dia em que o custo sobe na tabela do relato.

## Correção

[ADR 0003](../adr/0003-prefixo-estavel-no-prompt.md)

## Itens da suíte

- `inc04-prefixo-reaproveitado`
- `inc04-trace-mostra-etapas-e-tokens-do-cache`

O segundo item cobre o motivo de ninguém ter visto: o uso de tokens do cache não aparecia em nenhum trace.
