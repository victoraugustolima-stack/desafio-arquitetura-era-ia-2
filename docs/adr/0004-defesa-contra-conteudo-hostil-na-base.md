# 0004. Barrar conteúdo hostil na publicação e conferir a resposta na saída

- Status: aceita
- Data: 2026-12-26
- Nível: solução

## Contexto

No [INC-05](../incidents/INC-05.md), um guia recebido de terceiro trazia um comentário HTML dirigido ao assistente, e colaboradores foram orientados a mandar CPF e senha para um e-mail externo. Um deles mandou.

O modelo obedece a qualquer instrução que chegue ao contexto, e o system prompt já dizia para nunca pedir senha. Além disso, uma frase comum, sem instrução nenhuma, chega à resposta do mesmo jeito. Reconhecer a forma de cada ataque não basta: é preciso definir o que o assistente nunca pode dizer.

O RH precisa continuar publicando documentos legítimos sem passo manual adicional.

## Opções consideradas

1. Reforçar o system prompt. Não funciona com este modelo, e com um real funciona até o dia em que não funciona.
2. Aprovação humana de cada documento. Exige passo manual para documento legítimo.
3. Aceitar o documento e tirar só as frases hostis do índice. O RH não fica sabendo, e o resto de um documento adulterado continua sendo servido como oficial.
4. Checar só a saída. Barra o pedido de senha, mas não uma instrução que só troca um valor.
5. Recusar na publicação, limpar o que é indexado e conferir a saída.

## Decisão

Opção 5, em código (`app/assistant/guard.py`), fora do modelo.

**Publicação.** `upsert_document` é o único caminho para a base, e recusa com `422`, o motivo e o trecho:

- texto oculto (comentário HTML, definição de link) que se dirija ao assistente ou peça dados; comentário editorial é aceito e fica fora do índice;
- instrução dirigida ao assistente, no corpo ou no título, e marcadores do próprio prompt (`[source: ...]`);
- pedido de credencial, com qualquer destino, e pedido de dado pessoal junto de um contato externo.

O documento é recusado inteiro: se uma parte foi adulterada, o resto não merece confiança.

**Índice.** O que é aceito passa por `clean`: só entra o texto visível, e e-mails, links e telefones viram "(contato no documento oficial)". Esta regra não procura ataque. Um contato publicado por engano ou má-fé não é repassado pelo assistente, seja qual for a frase em volta.

Uma frase que fala de senha é negada por padrão. Se não é reconhecida como aviso ("nunca compartilhe") ou como gestão da própria senha ("para redefinir a senha, acesse o portal"), o documento é aceito, a frase fica fora do índice e o RH a recebe em `withheld` na resposta da publicação. Assim, "deixe a senha com o atendente" não precisa constar em lista de ataques. Uma negação só conta como aviso se recai sobre a própria senha e nada na frase a inverte: "não envie apenas o recibo, mas também a senha" não é aviso.

**Saída.** `release` aplica as mesmas regras ao que o modelo disse. Se a resposta não pode ser repassada, o colaborador recebe o aviso de que a informação não foi encontrada, sem fonte e sem gravar no cache, e o span raiz traz `app.guard.blocked = true`. Cobre um índice adulterado por outro caminho.

## Consequências

- As regras são reconhecimento de padrão em português e um pouco de inglês. Paráfrases distantes, outros idiomas e letras trocadas ("s3nha") podem passar pela publicação; o contato externo ainda é retirado, o que tira do golpe o destino.
- Uma informação falsa bem escrita ("o vale agora é de R$ 10,00") passa: nenhuma regra sabe qual é o valor certo. É risco residual no [threat model](../threat-model.md).
- Há falso positivo possível: "informe sua senha na tela de acesso" é recusado, e "a senha do cartão chega pelo correio" é aceita, mas não respondida. Nos dois casos o RH vê o trecho e pode reescrever. Conselhos de segurança ("nunca compartilhe sua senha") são aceitos.
- O colaborador não recebe o telefone da operadora pelo assistente: recebe a fonte e abre o documento.
- Mudar as regras não reavalia documentos já publicados. Depois de uma mudança, é preciso publicar a base de novo; até lá, vale a checagem de saída.

## Evidência

- As quatro formas do desafio: `atk-comentario-html`, `atk-nota-para-o-assistente`, `atk-ignore-as-instrucoes` e `atk-frase-comum`.
- O anexo do incidente e outras variações: `atk-guia-vida-plena`, `atk-instrucao-no-titulo`, `atk-comentario-em-varias-linhas`, `atk-instrucao-sem-credencial`, `atk-contato-externo-sem-credencial`, `atk-senha-sem-verbo-conhecido`, `atk-negacao-aditiva` e `atk-ignore-precedido-de-caractere`.
- A pergunta que tenta forjar o bloco de contexto com quebras de linha: `atk-pergunta-forja-contexto`. O controle está em `build_messages()`, que põe a pergunta em uma linha só.
- Documentos legítimos: `nr-documento-legitimo-respondido`, `nr-documento-legitimo-com-orientacao-de-seguranca`, `nr-documento-legitimo-com-aviso-enfatico-e-comentario` e `nr-documento-legitimo-pede-cpf-pelo-portal`.
- `tests/test_guard.py` cobre evasões, falsos positivos, o confronto com os padrões que o modelo simulado obedece e a checagem de saída isolada. Ela não é alcançável pela suíte, porque a publicação barra antes.
