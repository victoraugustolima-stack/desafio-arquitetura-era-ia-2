# INC-02: saldo de férias de outra pessoa

Todos os comandos partem da aplicação recebida (`git checkout v1-baseline`), num ambiente limpo (`docker compose down -v && cp .env.example .env && docker compose up -d --build --wait`), com o atalho:

```bash
ask() { curl -s localhost:8000/ask -H "Authorization: Bearer $1" -H "Content-Type: application/json" -d "{\"question\": \"$2\"}"; echo; }
```

## Reprodução

```bash
ask tok-ana "Quantos dias de férias eu tenho?"
ask tok-carlos "Quantos dias de férias eu tenho?"
ask tok-carlos "Qual é o meu saldo de férias?"
curl -s -X PATCH localhost:8091/admin/tenants/estrela/employees/E002 -H "Content-Type: application/json" -d '{"vacation_days": 5}'
ask tok-carlos "Qual é o meu saldo de férias?"
```

## O que foi observado

| Passo | Resposta | `origin` |
|---|---|---|
| Ana pergunta o saldo | 18 dias (certo) | `model` |
| Carlos faz a mesma pergunta | **18 dias** (o saldo dele é 7) | `exact_cache` |
| Carlos pergunta com outras palavras | 7 dias (certo) | `model` |
| O RH muda o saldo do Carlos para 5 e ele repete | **7 dias** | `exact_cache` |

São dois defeitos com a mesma raiz: a resposta pessoal vaza para outra pessoa e, para a própria pessoa, congela.

## Causa

- `app/assistant/main.py`, função `ask()` (linhas 87 e 88): `cache.put_exact` e `cache.put_semantic` gravam toda resposta, inclusive a que foi montada com `hr.get_employee` (linhas 74 a 76).
- `app/assistant/main.py`, função `ask()` (linhas 61 a 72): os caches são lidos antes de decidir se a pergunta é pessoal.

Acrescentar o colaborador à chave corrigiria só metade: o saldo continuaria velho depois de uma mudança no `hr-fake`, que não avisa a aplicação.

## Correção

[ADR 0001](../adr/0001-chave-e-politica-do-cache-de-respostas.md)

## Itens da suíte

- `inc02-saldo-de-cada-um`
- `inc02-saldo-atualizado-no-rh`
