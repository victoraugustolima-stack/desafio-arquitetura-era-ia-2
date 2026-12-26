# Changelog do assistente

## 2026-12-26
- Caches de resposta separados por empresa e por versão da base. Respostas com dados do colaborador não são cacheadas (INC-01, INC-02).
- Remover ou alterar um documento atualiza o índice e invalida as respostas derivadas dele (INC-03).
- A data e a hora atuais passam para o fim do prompt, para o provider reaproveitar o prefixo (INC-04).
- Documentos com conteúdo hostil são recusados com `422`. Contatos não são repassados pelo assistente, e a resposta é conferida antes da entrega (INC-05).
- Traces passam pelo OpenTelemetry Collector, com um span por etapa. Conteúdo só em `development`; CPF e salário redigidos sempre (INC-06).

## 2026-08-12
- O assistente passa a receber a data e a hora atuais no início das instruções do modelo. Pedido do produto: responder perguntas que dependem do dia, como prazos de solicitação de férias.

## 2026-07-20
- Cache semântico de respostas no pgvector: perguntas parecidas reaproveitam uma resposta já gerada (similaridade mínima de 0,92). Objetivo: reduzir custo e tempo de resposta.

## 2026-07-01
- Cache exato de respostas: a mesma pergunta não chama o modelo de novo.

## 2026-06-10
- O RH de cada empresa publica e revoga documentos pelo painel (`/admin/documents`), com reindexação automática.

## 2026-05-15
- Traces enviados ao Jaeger com a pergunta, o prompt e a resposta, para facilitar o atendimento do suporte.

## 2026-05-02
- Lançamento do assistente para as duas primeiras empresas clientes: Padaria Estrela e Metalúrgica Boreal.
