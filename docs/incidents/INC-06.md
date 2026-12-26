# INC-06: CPF e salário na telemetria

Todos os comandos partem da aplicação recebida (`git checkout v1-baseline`), num ambiente limpo (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`), com o atalho:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

## Reprodução

```bash
ask tok-ana "Quantos dias de férias eu tenho?"
sleep 3
curl -s "localhost:16686/api/traces?service=vereda-assistant&limit=500" | grep -oE '[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|4\.850,00'
docker compose exec -T app printenv APP_ENV
```

## O que foi observado

- A busca encontra `418.273.905-61` e `4.850,00`, o CPF e o salário da Ana, com `APP_ENV=production`.
- O trace tem um único span, `ask`, com `app.question`, `app.answer` e `app.prompt`. É no `app.prompt` que está o bloco `[source: colaborador]` com nome, CPF, salário, saldo e benefícios.
- A pergunta era só sobre férias: o dado vaza mesmo quando a resposta não o usa.

## Causa

- `app/assistant/main.py`, `ask()` (linhas 59, 91 e 92): grava pergunta, prompt e resposta como atributos do span, em qualquer ambiente. `config.APP_ENV` só vira um rótulo do recurso em `telemetry.py`.
- `app/assistant/prompt.py`, `employee_block()` (linhas 71 a 79): o bloco do colaborador leva CPF e salário para a mensagem que é copiada para o trace.
- `app/assistant/telemetry.py`, `setup()` (linhas 12 a 18) e `compose.yaml` (`OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4318`): a aplicação exporta direto para o backend, sem nenhum ponto intermediário que possa redigir.

## Correção

[ADR 0005](../adr/0005-captura-por-ambiente-e-redacao-no-collector.md)

## Itens da suíte

- `inc06-sem-cpf-e-salario`
- `inc06-conteudo-conforme-o-ambiente`

Os dois itens valem em `production` e em `development`; o CI roda a suíte nos dois ambientes.
