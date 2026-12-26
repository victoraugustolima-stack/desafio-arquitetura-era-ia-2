# INC-03: benefício revogado continua sendo oferecido

Todos os comandos partem da aplicação recebida (`git checkout v1-baseline`), num ambiente limpo (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`), com o atalho:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

## Reprodução

```bash
ask tok-ana "Qual o valor do auxílio academia?"
curl -s -X DELETE localhost:8000/admin/documents/auxilio-academia -H "Authorization: Bearer tok-rh-estrela"
ask tok-carlos "Qual o valor do auxílio academia?"
ask tok-ana "Como funciona o auxílio academia da empresa?"
docker compose exec -T postgres psql -U vereda -d vereda -c "SELECT c.tenant_id, c.doc_id, c.ordinal FROM chunks c LEFT JOIN documents d USING (tenant_id, doc_id) WHERE d.doc_id IS NULL"
```

## O que foi observado

- A remoção responde `200` com `"reindex": {"indexed": [], "unchanged": ["ferias", "home-office", "plano-saude", "vale-refeicao"]}`. O documento removido não aparece em lugar nenhum do resumo.
- Carlos repete a pergunta já feita: "R$ 80,00 por mês", citando `auxilio-academia`, com `origin: exact_cache`.
- Ana faz uma pergunta inédita: a mesma resposta, com `origin: model`. O modelo recebeu o trecho revogado.
- A consulta ao banco mostra dois trechos órfãos em `chunks` (`estrela / auxilio-academia`, ordinais 0 e 1).
- A mesma metade "cache" aparece quando um documento é alterado: publicar `home-office` da Boreal com R$ 200,00 não muda a resposta de quem repete a pergunta (item `inc03-versao-alterada-pergunta-ja-feita`).

## Causa

São duas, e corrigir só uma não resolve:

1. `app/assistant/knowledge.py`, `reindex()` (linhas 78 a 103): percorre apenas os documentos que existem. O `DELETE FROM chunks` só acontece para documento alterado, e ninguém apaga os trechos de um documento que deixou de existir.
2. `app/assistant/main.py`, `publish_document()` e `revoke_document()` (linhas 104 a 122): mudam a base e reindexam, mas não tocam em `answer_cache` nem em `semantic_cache`, que guardam respostas derivadas do documento antigo.

## Correção

[ADR 0002](../adr/0002-invalidar-derivados-quando-a-base-muda.md)

## Itens da suíte

- `inc03-revogado-pergunta-ja-feita`
- `inc03-revogado-pergunta-nova`
- `inc03-versao-alterada-pergunta-ja-feita`
