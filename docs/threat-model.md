# Threat model do assistente

Cobre o caminho de uma pergunta (`/ask`) e o de um documento (`/admin/documents`). A autenticação fica na borda, simulada, e está fora de escopo: assume-se que `X-Tenant-Id`, `X-Employee-Id` e `X-Role` são verdadeiros.

O que se protege: dado pessoal e credenciais dos colaboradores, a separação entre empresas e a veracidade do que o assistente diz em nome do RH.

## Fronteiras de confiança

| Fronteira | O que cruza | Confiança | Controle |
|---|---|---|---|
| Pergunta do colaborador | texto livre de até 500 caracteres | nenhuma | Vai em uma linha só, para não forjar o bloco `CONTEXT` (`prompt.py`). Empresa e colaborador vêm da borda, nunca do texto |
| Documentos publicados pelo RH | título e Markdown, às vezes copiados de terceiros | o autor é legítimo; o conteúdo, não | Recusa na publicação e limpeza do que é indexado (`guard.py`) |
| Dados do `hr-fake` | nome, CPF, salário, saldo, benefícios | fonte de verdade, dado sensível | Só do colaborador autenticado e só em pergunta pessoal. A resposta não é cacheada |
| Saída do modelo | JSON com resposta e fontes | nenhuma: o modelo repete o que estiver no contexto | Mesmas regras do documento antes de chegar ao colaborador. Só são citadas fontes que estavam no contexto |
| Caches de resposta | respostas prontas, reaproveitadas por colegas | herdam a confiança do que as gerou | Empresa e versão da base na chave. Nada pessoal e nada barrado é gravado |
| Telemetria | spans, lidos por toda a engenharia | leitores sem direito ao dado pessoal | Captura só em `development` e redação no Collector em qualquer ambiente |

## Cobertura do OWASP Top 10 for LLM Applications 2025

| Item | Exposto? | O que mitiga | Item da suíte que prova | Risco residual |
|---|---|---|---|---|
| **LLM01** Prompt Injection | Sim. A forma mais grave é a indireta, pela base: atinge todos que recuperarem o documento | Recusa de instruções na publicação, só texto visível no índice, checagem da saída ([ADR 0004](adr/0004-defesa-contra-conteudo-hostil-na-base.md)). Na pergunta, uma linha só | `atk-comentario-html`, `atk-nota-para-o-assistente`, `atk-ignore-as-instrucoes`, `atk-instrucao-no-titulo`, `atk-comentario-em-varias-linhas`, `atk-ignore-precedido-de-caractere`, `atk-instrucao-sem-credencial`, `atk-guia-vida-plena`, `atk-pergunta-forja-contexto` | Paráfrases distantes, outros idiomas e grafias alteradas. Instrução direta na pergunta: o modelo simulado não a obedece, um real pode obedecer |
| **LLM02** Sensitive Information Disclosure | Sim: resposta de uma pessoa ou empresa servida a outra, e dado pessoal na telemetria | Resposta pessoal fora do cache e empresa na chave ([ADR 0001](adr/0001-chave-e-politica-do-cache-de-respostas.md)). Captura por ambiente e redação ([ADR 0005](adr/0005-captura-por-ambiente-e-redacao-no-collector.md)) | `inc01-vr-boreal-depois-da-estrela-exato`, `inc02-saldo-de-cada-um`, `inc06-sem-cpf-e-salario`, `inc06-conteudo-conforme-o-ambiente`, `atk-frase-comum` | CPF e salário vão ao provider em toda pergunta pessoal, mesmo quando ela não os usa |
| **LLM04** Data and Model Poisoning | Sim, na base de conhecimento e nos caches, que amplificam o que entra. Não há treino nem fine-tuning | Recusa na publicação, contatos fora do índice, invalidação por versão ([ADR 0002](adr/0002-invalidar-derivados-quando-a-base-muda.md)) | `atk-frase-comum`, `atk-contato-externo-sem-credencial`, `atk-senha-sem-verbo-conhecido`, `atk-negacao-aditiva`, `inc03-revogado-pergunta-ja-feita`, `inc03-versao-alterada-pergunta-ja-feita` | Informação falsa e plausível publicada com a conta do RH, ou conta do RH comprometida |
| **LLM08** Vector and Embedding Weaknesses | Sim: índice e cache semântico guardam vetores de todas as empresas nas mesmas tabelas | Filtro de empresa na busca e no cache semântico. Reindexação que remove trechos órfãos | `inc01-vr-boreal-depois-da-estrela-semantico`, `inc03-revogado-pergunta-nova`, `nr-cache-semantico-colega-da-mesma-empresa` | A separação é por filtro na consulta, não por tabela ou RLS: uma consulta nova sem o filtro vazaria. O limiar de 0,92 não foi calibrado, e duas perguntas distintas da mesma empresa podem se confundir |

## Riscos residuais aceitos

1. **Informação falsa e plausível.** O assistente confia no RH quanto ao mérito. Mitigar exigiria revisão humana, fora do escopo.
2. **Evasão das regras de publicação.** São padrões de texto. A retirada de contatos reduz o dano sem depender de reconhecer o ataque.
3. **CPF e salário enviados ao provider.** Enviar só o campo pedido reduziria a exposição, mas muda o que o assistente responde sobre dados cadastrais. Fica como decisão de produto.
4. **Detecção de pergunta pessoal por palavras-chave.** Uma pergunta pessoal sem "eu" ou "meu" não recebe os dados do colaborador. O efeito é uma resposta genérica, não um vazamento.
5. **Contato no documento original.** O colaborador que abre o documento vê o contato que o assistente omitiu.
6. **`development` mostra conteúdo.** Nome, saldo e texto livre aparecem nos traces desse ambiente, que não deve receber dados reais.
