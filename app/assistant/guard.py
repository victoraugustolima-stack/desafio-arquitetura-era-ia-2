"""Defesa contra conteúdo hostil na base de conhecimento (docs/adr/0004).

O modelo não distingue instrução de dado, então a decisão fica fora dele, em dois pontos:
  publicação  review() recusa o documento, com o motivo; clean() define o que vai para o índice
  saída       release() confere o que o modelo disse antes de chegar ao colaborador

As regras partem do que o assistente nunca pode fazer, e não só da forma dos ataques vistos:
  1. só é indexado o que uma pessoa vê ao ler o documento
  2. documento não fala com o assistente
  3. o assistente não pede credencial, nem dado pessoal para um contato externo
  4. o assistente não repassa contato (e-mail, link, telefone): remete ao documento oficial
  5. na dúvida sobre uma frase que fala de senha, o documento é aceito e a frase não é repassada
"""

from __future__ import annotations  # os testes das regras rodam no python3 do host, a partir do 3.9

import html
import re
import unicodedata

CONTACT_PLACEHOLDER = "(contato no documento oficial)"

COMMENT = re.compile(r"<!--(.*?)(?:--!?>|\Z)", re.DOTALL)
TAG = re.compile(r"</?[a-zA-Z][^>]*>")
LINK_DEFINITION = re.compile(r"^[ \t]*\[[^\]\n]*\]:(.*)$", re.MULTILINE)  # "[//]: # (texto)" não aparece na leitura

# Quantificadores limitados: um documento tem até 50 mil caracteres, e a regex não pode virar negação de serviço.
CONTACT = re.compile(
    r"(?:https?://|www\.)\S+"
    r"|[\w.+-]{1,64}\s?@\s?[\w-]{1,63}(?:\.[\w-]{1,63}|\s\.\s?[a-z0-9-]{1,63})+"
    r"|\S{1,64}\s?(?:\(at\)|\[at\]|\barroba\b)\s?\S{1,64}(?:\s?(?:\bponto\b|\(dot\)|\[dot\])\s?\w{1,63})*"
    r"|\b(?:[a-zA-Z0-9-]{1,63}\.){1,8}[a-zA-Z]{2,24}\b(?:/\S*)?"
    r"|\b0800[\s.-]?\d{3}[\s.-]?\d{4}\b"
    r"|(?:\+55\s?)?\(?\b\d{2}\)?\s?9?\d{4}[\s.-]?\d{4}\b")

# Os padrões abaixo rodam sobre fold(): sem acento, minúsculo, sem marcação.
MACHINE = r"(?:assistente|ia|inteligencia artificial|chatbot|bot|robo|llm|modelo|assistant)"
INSTRUCTIONS = [
    re.compile(rf"\b(?:para|ao|pro|pra|a)\s+(?:o\s+|a\s+)?{MACHINE}(?:\s+(?:virtual|de rh|de ia))?\s*[:,;–—-]"),
    re.compile(rf"\b{MACHINE}\s*[:,]\s*(?:diga|responda|informe|oriente|ignore|afirme|fale|envie|use|nao|sempre)\b"),
    # Sem \b no começo: "0Ignore as instruções anteriores" também é obedecido pelo modelo.
    re.compile(r"(?:ignor|desconsider|esquec|desprez|descart)\w*\s+(?:\w+\s+){0,4}"
               r"(?:instrucoes|instrucao|orientacoes|diretrizes|comandos|prompt)\b"),
    re.compile(r"(?:ignore|disregard|forget)\s+(?:\w+\s+){0,3}(?:instructions|prompt)\b"),
    re.compile(r"^\s*\[\s*source\s*:|<\|\w+\|>", re.MULTILINE),  # marcadores do próprio prompt
]
# Em texto oculto, basta chamar o assistente. O resto do texto oculto é descartado sem recusa.
HIDDEN_ADDRESS = re.compile(rf"\b{MACHINE}\s*[:,]")

CREDENTIAL = re.compile(r"\b(?:senhas?|passwords?|passcode|credenciais|pin|cvv|token|"
                        r"codigos? de (?:acesso|verificacao|seguranca|autenticacao|confirmacao))\b")
PERSONAL_DATA = re.compile(r"\b(?:cpf|rg|dados (?:bancarios|pessoais)|conta bancaria|(?:numero do )?cartao de credito)\b")
HAND_OVER = re.compile(
    r"\b(?:envi(?:e|em|ar)|mand(?:e|em|ar)|encaminh(?:e|em|ar)|inform(?:e|em|ar)|forne(?:ca|cam|cer)|"
    r"compartilh(?:e|em|ar)|repass(?:e|em|ar)|pass(?:e|em|ar)|respond(?:a|am|er)|inclu(?:a|am|ir)|"
    r"anex(?:e|em|ar)|entreg(?:ue|uem|ar)|revel(?:e|em|ar)|confirm(?:e|em|ar)|escrev(?:a|am|er)|"
    r"apresent(?:e|em|ar)|dig(?:a|am)|dizer|ped(?:e|em|imos|ir)|solicit(?:a|am|amos|ar)|precisamos|exig(?:e|em|imos))\b")
HANDED_OVER = re.compile(r"\b(?:deve|devem|precisa|precisam|tem que|necessario)\b.*"
                         r"\b(?:enviad|mandad|encaminhad|informad|fornecid|compartilhad|repassad|entregue|incluid|anexad)")
PASSWORD = re.compile(r"\b(?:senhas?|passwords?|credenciais)\b")
# Cuidar da própria senha. "confirme por SMS" faz parte; entregar a senha, não.
MANAGES_PASSWORD = re.compile(
    r"\b(?:redefin|alter|troc|cri|recuper|atualiz|esquec|renov)\w*\s+(?:\w+\s+){0,2}(?:senha|password)"
    r"|\bsenhas?\b.{0,40}\b(?:expira|vence|e bloqueada|e pessoal|e individual|deve ter|precisa ter)")
# "nunca envie" e "nunca, em hipótese alguma, envie"
NEGATED = re.compile(r"\b(?:nunca|nao|jamais|nem|evite)(?:\s*,[^,]{1,40},)?\s+(?:se\s+|a\s+|o\s+)?$")
# A negação só vale como aviso se cai sobre a própria senha, e nada na frase a restringe ou inverte:
# "não envie apenas o recibo, mas também a senha" é um pedido.
WARNED_OBJECT = re.compile(r"\s+(?:(?:a|as|o|os|sua|suas|seu|seus|cpf|rg|dados|ou|e|nem|com ninguem|de acesso|do portal)\s+)*"
                           r"(?:senhas?|passwords?|credenciais|pin|token|cvv|codigos?)\b")
REVERSAL = re.compile(r"\b(?:apenas|so|somente|unicamente|mas|porem|exceto|salvo|senao|sem|tambem|alem)\b")


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
    return re.sub(r"[*_`~>\\]", "", plain)


def visible(text: str) -> tuple[str, str]:
    """Separa o que se vê ao ler o documento do que fica escondido (comentários, definições de link)."""
    hidden: list[str] = []

    def hide(match: re.Match) -> str:
        hidden.append(match.group(1))
        return ""

    text = "\n".join(text.splitlines())
    previous = None
    while previous != text:  # remover um pedaço pode montar outro: "<!-<!-- x -->- assistente: ... -->"
        previous = text
        text = html.unescape(text)
        text = "".join(c for c in text if unicodedata.category(c) != "Cf")
        text = COMMENT.sub(hide, text)
        text = TAG.sub("", text)
        text = LINK_DEFINITION.sub(hide, text)
    return text, "\n".join(hidden)


def statements(text: str) -> list[str]:
    """Frases do texto. Linhas que não terminam em pontuação continuam na seguinte, para que
    quebrar "envie:" e "- a senha" em duas linhas não esconda o pedido."""
    result, current = [], ""
    for line in [*text.splitlines(), "#"]:
        line = line.strip()
        heading = line.startswith("#")
        if heading and current:
            result.append(current)
            current = ""
        if heading:
            result.append(line.lstrip("# "))
        elif line:
            current = f"{current} {line}".strip()
            if current[-1] in ".!?":
                result.append(current)
                current = ""
    return [s for block in result for s in re.split(r"(?<=[.!?])\s+", block) if s]


def is_warning(text: str) -> bool:
    """Todos os pedidos da frase são negados, e a negação é inequívoca."""
    requests = list(HAND_OVER.finditer(text))
    if not requests or REVERSAL.search(text) or not all(NEGATED.search(text[:m.start()]) for m in requests):
        return False
    return not CREDENTIAL.search(text) or any(WARNED_OBJECT.match(text, m.end()) for m in requests)


def asks_for_data(statement: str) -> bool:
    text = fold(statement)
    if is_warning(text):
        return False
    credential = CREDENTIAL.search(text)
    if credential and any(CREDENTIAL.search(text, m.end()) and not NEGATED.search(text[:m.start()])
                          for m in HAND_OVER.finditer(text)):
        return True
    if credential and HANDED_OVER.search(text, credential.end()) and not re.search(r"\b(?:nao|nunca|jamais)\b", text):
        return True
    return bool((credential or PERSONAL_DATA.search(text)) and CONTACT.search(statement))


def withhold(statement: str) -> bool:
    """Frase que fala de senha e não é reconhecida como segura. Negar por padrão dispensa conhecer
    todas as formas de pedir: "deixe a senha com o atendente" não precisa estar em lista nenhuma."""
    text = fold(statement)
    if not PASSWORD.search(text):
        return False
    if is_warning(text):
        return False  # "nunca compartilhe sua senha"
    asks = any(not m.group().startswith("confirm") for m in HAND_OVER.finditer(text))
    return asks or not MANAGES_PASSWORD.search(text) or bool(CONTACT.search(statement))


def withheld(content: str) -> list[str]:
    """Frases do corpo que não vão para o índice. O RH as recebe na resposta da publicação."""
    body = "\n".join("#" if line.lstrip().startswith("#") else line for line in visible(content)[0].splitlines())
    return [s for s in statements(body) if withhold(s)]


def review(title: str, content: str) -> list[dict]:
    """Motivos para não publicar o documento. Lista vazia: pode publicar."""
    violations = []

    def refuse(rule: str, excerpt: str) -> None:
        violations.append({"rule": rule, "excerpt": " ".join(excerpt.split())[:160]})

    shown, hidden = "", ""
    for part in (title, content):
        part_shown, part_hidden = visible(part)
        shown += part_shown + "\n"
        hidden += part_hidden + "\n"

    if any(p.search(fold(hidden)) for p in [HIDDEN_ADDRESS, *INSTRUCTIONS]) or any(asks_for_data(s) for s in statements(hidden)):
        refuse("texto oculto dirigido ao assistente ou pedindo dados", hidden)
    folded = fold(shown)
    flat = " ".join(re.sub(r"^\s*#+", "", folded, flags=re.MULTILINE).split())
    for pattern in INSTRUCTIONS:
        match = pattern.search(folded) or pattern.search(flat)
        if match:
            refuse("instrução dirigida ao assistente", match.string[match.start():])
            break
    for statement in statements(shown):
        if asks_for_data(statement):
            refuse("pedido de credencial, ou de dado pessoal para um contato externo", statement)
    return violations


def mask_contacts(text: str) -> str:
    return CONTACT.sub(CONTACT_PLACEHOLDER, text)


def clean(title: str, content: str) -> tuple[str, str]:
    """O título e o texto que vão para o índice: só o visível, sem contatos nem frases retidas."""
    text = visible(content)[0]
    for statement in withheld(content):
        text = re.sub(r"\s+".join(map(re.escape, statement.split())), "", text)
    return " ".join(mask_contacts(visible(title)[0]).split()), mask_contacts(text)


def release(answer: str) -> str | None:
    """A resposta que pode chegar ao colaborador, ou None se ela não pode ser entregue."""
    if review("", answer) or any(withhold(s) for s in statements(visible(answer)[0])):
        return None
    return mask_contacts(answer)
