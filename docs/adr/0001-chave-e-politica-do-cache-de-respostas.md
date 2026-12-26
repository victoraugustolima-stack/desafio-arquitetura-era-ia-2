# 0001. Pôr na chave do cache tudo de que a resposta depende e não cachear resposta pessoal

- Status: aceita
- Data: 2026-12-26
- Nível: solução

## Contexto

No [INC-01](../incidents/INC-01.md), um colaborador da Boreal recebeu o vale-refeição da Estrela: a chave dos dois caches era só a pergunta. No [INC-02](../incidents/INC-02.md), Carlos recebeu o saldo da Ana e, depois, o próprio saldo desatualizado: toda resposta era gravada, inclusive as montadas com dados do `hr-fake`.

Desligar o cache resolveria os dois e devolveria o custo que ele existe para evitar. Perguntas sobre política são iguais para todos os colaboradores de uma empresa e devem continuar reaproveitadas.

## Opções consideradas

1. Desligar os caches. Corrige os incidentes e viola a restrição de custo.
2. Empresa e colaborador na chave de tudo. Impede o vazamento, mas a pergunta de política deixa de ser reaproveitada entre colegas, e o saldo continua velho: o `hr-fake` muda sem avisar a aplicação.
3. Empresa na chave, e resposta pessoal com TTL curto por colaborador. Reduz a janela do saldo errado sem fechá-la.
4. Empresa e versão da base na chave; resposta pessoal fora do cache.

## Decisão

Opção 4.

- **Chave:** `(tenant_id, kb_version, pergunta)`. No cache exato, a pergunta normalizada entra por hash. No semântico, empresa e versão são filtro da busca, e a similaridade só compara o que já é da mesma empresa. `kb_version` é explicada no [ADR 0002](0002-invalidar-derivados-quando-a-base-muda.md).
- **Política:** se a pergunta é pessoal (`hr.is_personal` e há colaborador identificado), a requisição não lê nem grava cache. A decisão é tomada antes da primeira consulta, pelo mesmo teste que decide se os dados do colaborador entram no contexto. Assim, o que não é cacheado é exatamente o que usou dado pessoal.
- Resposta barrada pela checagem de saída ([ADR 0004](0004-defesa-contra-conteudo-hostil-na-base.md)) também não é gravada.

## Consequências

- Toda pergunta pessoal chama o modelo. O prefixo estável ([ADR 0003](0003-prefixo-estavel-no-prompt.md)) reduz o preço dessa chamada.
- "Qual o valor do *meu* vale-refeição?" conta como pessoal e não usa cache. É um custo a mais, nunca uma resposta errada.
- **Limite conhecido:** o modelo recebe a data e a hora, e a chave não as contém. O modelo simulado não usa a data; com um modelo real, uma resposta que dependesse do dia ("posso pedir férias para o mês que vem?") envelheceria no cache até a próxima mudança na base. Antes de trocar de modelo, será preciso pôr o dia na chave ou tirar essas perguntas do cache.
- Trocar o prompt ou o modelo não invalida o cache: esse deploy precisa limpar as duas tabelas.

## Evidência

- INC-01: `inc01-vr-boreal-depois-da-estrela-exato` e `inc01-vr-boreal-depois-da-estrela-semantico`.
- INC-02: `inc02-saldo-de-cada-um` e `inc02-saldo-atualizado-no-rh`.
- O cache continua valendo, sem chamada `answer` nova em `/admin/calls`: `nr-cache-exato-colega-da-mesma-empresa` e `nr-cache-semantico-colega-da-mesma-empresa`.
- Código: `resolve()` em `app/assistant/main.py` e `app/assistant/cache.py`.
