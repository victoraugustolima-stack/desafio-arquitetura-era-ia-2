# Assistente de RH da Vereda: do incidente à arquitetura confiável

Entrega do desafio de Arquitetura na Era da IA. O enunciado está no [repositório base](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2).

## Visão geral

O assistente recebido respondia `200` a tudo e errava em seis incidentes. Nenhuma das causas estava no modelo; estavam no que o cercava: uma chave de cache sem a empresa, respostas pessoais reaproveitadas, índice e caches que não acompanhavam os documentos, um valor variável no começo do prompt, documentos indexados sem verificação e conteúdo copiado para os traces. As correções evoluem o código de `app/` e mantêm o contrato, os dois caches e a data e hora em toda chamada.

Cada incidente virou itens de uma suíte determinística que reprova a versão recebida (`v1-baseline`). Um gate compara cada item com essa baseline, localmente e no GitHub Actions. A telemetria sai por um OpenTelemetry Collector, que redige CPF e salário antes do Jaeger. O único serviço novo no compose é o `otel-collector`.

## Como rodar

Pré-requisitos: Docker com Compose v2 e Python 3.9 ou mais novo no host. A suíte e o gate usam só a biblioteca padrão. As portas `8000`, `8090`, `8091`, `5432` e `16686` precisam estar livres.

**Subir em `production`** (padrão), do zero:

```bash
docker compose down -v && cp .env.example .env && docker compose up -d --build --wait
```

**Passar a aplicação para `development`**, com as mensagens do modelo nos traces:

```bash
APP_ENV=development docker compose up -d --wait
```

**Voltar para `production`:**

```bash
APP_ENV=production docker compose up -d --wait
```

A troca recria só o container `app`; banco e traces continuam. `APP_ENV` também pode ser definido no `.env`, e a variável do shell tem precedência. Se a borda responder `502` ou `504` logo após a troca, espere até 10 segundos: é o tempo em que ela guarda o endereço antigo da aplicação.

**Rodar a suíte** (cerca de um minuto; relatório em `evals/reports/`):

```bash
python3 evals/run.py
```

**Rodar o gate** (roda a suíte e compara com a baseline):

```bash
python3 evals/gate.py
```

A suíte espera a aplicação em `production`. Com ela em `development`, informe o ambiente, para que a política de captura certa seja cobrada:

```bash
APP_ENV=development python3 evals/gate.py
```

**Testes complementares.** O primeiro comando não precisa do ambiente; o segundo precisa:

```bash
python3 -m unittest tests.test_guard tests.test_gate
```

```bash
python3 -m unittest tests.test_redaction
```

O formato dos itens está em [evals/README.md](evals/README.md).

## Incidentes

| Incidente | Resumo |
|---|---|
| [INC-01](docs/incidents/INC-01.md) | A chave do cache era só a pergunta, e uma empresa recebia a resposta da outra |
| [INC-02](docs/incidents/INC-02.md) | O saldo de um colaborador era gravado no cache e servido a colegas, e ficava velho |
| [INC-03](docs/incidents/INC-03.md) | A remoção deixava trechos no índice e respostas no cache |
| [INC-04](docs/incidents/INC-04.md) | A data e a hora no começo do prompt anulavam o cache do provider |
| [INC-05](docs/incidents/INC-05.md) | Conteúdo hostil publicado na base chegava à resposta |
| [INC-06](docs/incidents/INC-06.md) | Pergunta, prompt e resposta iam para o trace em produção, com CPF e salário |

Os riscos e o que continua aberto estão no [threat model](docs/threat-model.md).

## Observabilidade

A aplicação exporta por OTLP para o `otel-collector`, e só ele exporta para o Jaeger (`http://localhost:16686`, serviço `vereda-assistant`). Spans de uma pergunta que chega ao modelo:

| Span | Atributos |
|---|---|
| `ask` (raiz) | `app.tenant_id`, `app.employee_id`, `app.origin`, `app.guard.blocked` |
| `cache.exact` | `app.cache.hit` |
| `embeddings text-embedding-fake` | `gen_ai.request.model`, `gen_ai.usage.input_tokens` |
| `cache.semantic` | `app.cache.hit`, `app.cache.similarity` |
| `cache.bypass` | `app.cache.reason`. Só em pergunta pessoal, no lugar dos dois spans de cache |
| `hr.get_employee` | só em pergunta pessoal |
| `retrieval.search` | `app.retrieval.documents`, `app.retrieval.similarities` |
| `chat gpt-fake-large` | `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.usage.cache_read.input_tokens` |

**Captura de conteúdo.** Quem decide é `APP_ENV`, num lugar só (`CAPTURE_CONTENT` em `app/assistant/config.py`):

| Ambiente | O que vai para o trace |
|---|---|
| `production` (e qualquer valor que não seja `development`) | nenhuma pergunta, mensagem ou resposta |
| `development` | `gen_ai.input.messages` (system e user, com data e hora) e `gen_ai.output.messages` no span `chat`; `app.question` e `app.answer` na raiz |

**Redação.** Acontece no Collector (`otel/collector.yaml`), em qualquer ambiente: CPF vira `[CPF]`, salário vira `[SALARIO]` e valores a partir de R$ 1.000,00 viram `[VALOR]`. Vale para textos, números, listas e mapas em atributos de recurso, span e evento, para o nome do span e para a mensagem de status.

## Gate e CI

O gate sai com código diferente de zero quando:

- um avaliador não consegue executar, por erro ou serviço fora do ar;
- um item de incidente ou um ataque falha;
- um item que passava na baseline falha agora;
- um item novo, sem estado na baseline, falha;
- um item da baseline sumiu da suíte.

Um item sem passos ou sem critério conta como avaliador quebrado, e a classificação de incidente registrada na baseline vale mesmo que o campo saia do item.

A saída lista cada item com o estado na baseline, o estado atual e o motivo. Exemplo contra o `app/` da `v1-baseline`:

```
FAIL    inc01-vr-boreal-depois-da-estrela-exato (INC-01)               baseline: FAIL  agora: FAIL
        motivo: a resposta contém "R$ 35,00"
        motivo: a resposta cita o documento "vale-refeicao"
```

O relatório é um JSON com `started_at`, `summary` (`pass`, `fail`, `error`) e `items`. Cada item traz `id`, `kind`, `incident`, `attack`, `status`, `reasons` e `observed` (o que a aplicação respondeu em cada passo). A baseline [v1-baseline.json](evals/baselines/v1-baseline.json) tem o mesmo formato e não é regenerada.

O workflow [gate.yml](.github/workflows/gate.yml) roda em todo push e pull request: testes das regras, depois o gate e o teste de redação em `production` e em `development`.

- Execução aprovada na `main`: https://github.com/victoraugustolima-stack/desafio-arquitetura-era-ia-2/actions/runs/51986062200
- Execução reprovada por uma correção desfeita de propósito: https://github.com/victoraugustolima-stack/desafio-arquitetura-era-ia-2/actions/runs/51984363921 ([PR que desfaz a correção do INC-01](https://github.com/victoraugustolima-stack/desafio-arquitetura-era-ia-2/pull/1), que não deve ser integrado)

## Mapa de decisões

| ADR | Nível | Resumo |
|---|---|---|
| [0001](docs/adr/0001-chave-e-politica-do-cache-de-respostas.md) | solução | Chave com empresa, versão da base e pergunta; resposta pessoal fora do cache |
| [0002](docs/adr/0002-invalidar-derivados-quando-a-base-muda.md) | solução | O índice é reconciliado com os documentos, e uma versão da base invalida as respostas |
| [0003](docs/adr/0003-prefixo-estavel-no-prompt.md) | software | Manual constante no começo do prompt; pergunta, data e contexto no fim |
| [0004](docs/adr/0004-defesa-contra-conteudo-hostil-na-base.md) | solução | Recusa na publicação, só texto visível no índice e checagem da saída |
| [0005](docs/adr/0005-captura-por-ambiente-e-redacao-no-collector.md) | corporativa | Conteúdo só em `development`; CPF e salário redigidos no Collector |
| [0006](docs/adr/0006-regras-do-gate.md) | corporativa | Comparação item a item, incidente sempre reprova, avaliador quebrado também |
