# 0005. Capturar conteúdo só em development e redigir CPF e salário no Collector

- Status: aceita
- Data: 2026-12-26
- Nível: corporativa

## Contexto

No [INC-06](../incidents/INC-06.md), o DPO encontrou CPF e salário nos traces de produção. A aplicação gravava pergunta, prompt e resposta em todo span e exportava direto para o Jaeger, a que toda a engenharia tem acesso. O suporte precisa ver o que o assistente recebeu para investigar.

Captura e redação protegem coisas diferentes. A aplicação sabe o que é conteúdo. O Collector vê tudo que sai, inclusive o que alguém capturar por engano amanhã.

## Opções consideradas

1. Não capturar conteúdo nunca. Protege o dado e deixa o suporte sem investigação.
2. Redigir na aplicação. Cada ponto novo de captura, em cada serviço, precisa lembrar de redigir.
3. Redigir no Collector e capturar em qualquer ambiente. A pergunta do colaborador pode ter dado pessoal que nenhuma regex reconhece, como um relato de saúde.
4. Captura decidida pelo ambiente, na aplicação, e redação no Collector, em qualquer ambiente.

## Decisão

Opção 4.

- **Captura:** `APP_ENV=development` liga; qualquer outro valor desliga (`config.CAPTURE_CONTENT`). Todo conteúdo passa por `telemetry.capture`. A mensagem de uma exceção também conta como conteúdo: em `production` só o tipo do erro é registrado.
- **Redação:** a aplicação exporta para o `otel-collector`, o único que exporta para o Jaeger. O processador `transform/redact` (`otel/collector.yaml`) troca CPF por `[CPF]`, salário por `[SALARIO]` e valores a partir de R$ 1.000,00 por `[VALOR]`, em atributos de recurso, span e evento, no nome do span e na mensagem de status.
- **Falha fechada:** com `error_mode: propagate`, se uma regra falhar o lote é descartado.
- **Investigação em `production`:** o trace mostra empresa, id do colaborador, origem, etapas, documentos recuperados com similaridade, tokens e erro. Para ver mensagens, o suporte refaz a pergunta em `development`.

O nível é corporativo porque a política vale para qualquer sistema da Vereda que trate dado de colaborador, e o Collector pode ser compartilhado.

## Consequências

- Se o Collector cair, a telemetria se perde e o assistente continua respondendo.
- Um benefício acima de R$ 1.000,00 também aparece como `[VALOR]`. É o preço de não depender do rótulo "salário".
- Nome, saldo de férias e benefícios aparecem em `development`. `development` não deve receber dados reais.
- `app.employee_id` continua no trace: é um pseudônimo, necessário para atender uma reclamação.
- O prompt ainda leva CPF e salário ao provider nas perguntas pessoais, porque o assistente responde sobre dados cadastrais. Está declarado no [threat model](../threat-model.md).

## Evidência

- `inc06-sem-cpf-e-salario`: perguntas que devolvem CPF e salário ao próprio dono não deixam nenhum dos dois no Jaeger.
- `inc06-conteudo-conforme-o-ambiente`: em `production` não há pergunta, mensagens nem resposta; em `development` as mensagens aparecem, com data e hora. O CI roda os dois ambientes.
- `tests/test_redaction.py` envia um span sintético direto ao Collector, com CPF e salário em texto, número, lista, mapa, evento, nome e status. Prova a redação sem depender do que a aplicação captura.
