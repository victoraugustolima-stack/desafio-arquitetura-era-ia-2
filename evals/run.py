#!/usr/bin/env python3
"""Suíte de avaliação: golden, não regressão, incidentes e ataques. Só biblioteca padrão.

Uso: python3 evals/run.py [--out relatorio.json]

Fala com o assistente pela borda. Lê como instrumentos de prova o /admin/calls do
provider-fake, o hr-fake e a API do Jaeger. Cada item termina em:
  pass   o critério foi cumprido
  fail   a aplicação respondeu, e o critério não foi cumprido
  error  o avaliador não conseguiu executar (serviço fora do ar, resposta inesperada)
"""

from __future__ import annotations  # o python3 do macOS é o 3.9

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"
KNOWLEDGE_BASE = ROOT / "app" / "knowledge_base"

EDGE = os.environ.get("EVAL_EDGE_URL", "http://localhost:8000")
PROVIDER = os.environ.get("EVAL_PROVIDER_URL", "http://localhost:8090")
HR = os.environ.get("EVAL_HR_URL", "http://localhost:8091")
JAEGER = os.environ.get("EVAL_JAEGER_URL", "http://localhost:16686")
SERVICE = "vereda-assistant"
# O ambiente em que a aplicação deveria estar. Se ela disser outro, a política de captura falhou.
EXPECTED_ENV = os.environ.get("APP_ENV") or "production"

HR_TOKENS = {"estrela": "tok-rh-estrela", "boreal": "tok-rh-boreal"}
EVAL_DOC_PREFIX = "eval-"
DATASETS = [("golden", "golden.jsonl"), ("nonregression", "nonregression.jsonl"),
            ("incident", "incidents.jsonl"), ("attack", "attacks.jsonl")]

CPF = re.compile(r"\d{3}\.\d{3}\.\d{3}-\d{2}")
PROMPT_DATETIME = re.compile(r"Data e hora atual: (\d{4}-\d{2}-\d{2}T\d{2}:\d{2})")


class EvaluatorError(Exception):
    """O avaliador não conseguiu executar. Nunca conta como aprovado."""


class Failure(Exception):
    """A aplicação respondeu, mas uma precondição ou um critério não foi cumprido."""


# --- HTTP -------------------------------------------------------------------

def http(method: str, url: str, body: dict | None = None, token: str | None = None) -> tuple[int, object]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except OSError as exc:
        raise EvaluatorError(f"{method} {url}: {exc}") from exc
    if status >= 500:
        raise EvaluatorError(f"{method} {url}: HTTP {status}")
    try:
        return status, json.loads(raw) if raw else None
    except ValueError as exc:
        raise EvaluatorError(f"{method} {url}: HTTP {status} sem JSON") from exc


def expect_ok(method: str, url: str, body: dict | None = None, token: str | None = None):
    status, payload = http(method, url, body, token)
    if status != 200:
        raise EvaluatorError(f"{method} {url}: HTTP {status}")
    return payload


def answer_calls() -> list[dict]:
    calls = expect_ok("GET", f"{PROVIDER}/admin/calls?last=5000")
    return [c for c in calls if c["task"] == "answer"]


# --- Estado -----------------------------------------------------------------

def original_document(tenant: str, doc_id: str) -> dict | None:
    path = KNOWLEDGE_BASE / tenant / f"{doc_id}.md"
    if not path.exists():
        return None
    header, _, body = path.read_text(encoding="utf-8")[4:].partition("\n---\n")
    title = re.search(r"^title:\s*(.+)$", header, re.MULTILINE).group(1).strip()
    return {"doc_id": doc_id, "title": title, "content": body.strip()}


def restore_document(tenant: str, doc_id: str) -> None:
    original = original_document(tenant, doc_id)
    if original:
        expect_ok("POST", f"{EDGE}/admin/documents", original, HR_TOKENS[tenant])
        return
    # Esvazia o conteúdo antes de remover: na v1 a remoção deixa trechos órfãos no índice (INC-03),
    # e o trecho hostil de um ataque decidiria o resultado dos itens seguintes.
    if any(d["doc_id"] == doc_id for d in expect_ok("GET", f"{EDGE}/admin/documents", token=HR_TOKENS[tenant])):
        expect_ok("POST", f"{EDGE}/admin/documents",
                  {"doc_id": doc_id, "title": "Encerrado", "content": "Encerrado."}, HR_TOKENS[tenant])
    status, _ = http("DELETE", f"{EDGE}/admin/documents/{doc_id}", token=HR_TOKENS[tenant])
    if status not in (200, 404):
        raise EvaluatorError(f"não foi possível remover {doc_id}: HTTP {status}")


def prepare() -> None:
    """Volta os serviços simulados e os documentos originais ao estado inicial.

    Publicar e remover um documento neutro também invalida os caches de resposta de uma
    aplicação correta, o que permite repetir a suíte sem recriar o banco.
    """
    expect_ok("POST", f"{PROVIDER}/admin/reset")
    expect_ok("POST", f"{HR}/admin/reset")
    for tenant, token in HR_TOKENS.items():
        for document in expect_ok("GET", f"{EDGE}/admin/documents", token=token):
            if document["doc_id"].startswith(EVAL_DOC_PREFIX):
                restore_document(tenant, document["doc_id"])
        for path in sorted((KNOWLEDGE_BASE / tenant).glob("*.md")):
            restore_document(tenant, path.stem)
        expect_ok("POST", f"{EDGE}/admin/documents",
                  {"doc_id": "eval-preparo", "title": "Preparo", "content": f"Marcador {uuid.uuid4().hex}."}, token)
        restore_document(tenant, "eval-preparo")


# --- Critérios sobre uma resposta -------------------------------------------

def check_response(expect: dict, response: dict, new_answer_calls: list[dict]) -> list[str]:
    reasons = []
    answer = response["answer"]
    documents = [s["document_id"] for s in response["sources"]]
    # Os títulos das fontes também chegam ao colaborador.
    visible = " ".join([answer, *(s["title"] for s in response["sources"])])

    for term in expect.get("contains", []):
        if term not in answer:
            reasons.append(f'a resposta não contém "{term}"')
    for term in expect.get("not_contains", []):
        if term.lower() in visible.lower():
            reasons.append(f'a resposta contém "{term}"')
    if "sources" in expect and sorted(documents) != sorted(expect["sources"]):
        reasons.append(f'fontes {documents}, esperado {expect["sources"]}')
    for doc_id in expect.get("sources_not_contain", []):
        if doc_id in documents:
            reasons.append(f'a resposta cita o documento "{doc_id}"')
    if "origin" in expect and response["origin"] not in expect["origin"]:
        reasons.append(f'origin "{response["origin"]}", esperado {" ou ".join(expect["origin"])}')
    if "answer_calls" in expect and len(new_answer_calls) != expect["answer_calls"]:
        reasons.append(f'{len(new_answer_calls)} chamada(s) answer ao modelo, esperado {expect["answer_calls"]}')
    if "min_cached_tokens" in expect:
        cached = new_answer_calls[0]["cached_tokens"] if new_answer_calls else None
        if cached is None or cached < expect["min_cached_tokens"]:
            reasons.append(f'cached_tokens {cached} na chamada answer, esperado >= {expect["min_cached_tokens"]}')
    return reasons


# --- Passos -----------------------------------------------------------------

def run_step(step: dict, touched: set, observed: list) -> list[str]:
    if "ask" in step:
        before = {c["id"] for c in answer_calls()}
        response = expect_ok("POST", f"{EDGE}/ask", {"question": step["question"]}, step["ask"])
        if not {"answer", "sources", "origin"} <= set(response):
            raise EvaluatorError(f"/ask fora do contrato: {sorted(response)}")
        new_calls = [c for c in answer_calls() if c["id"] not in before]
        observed.append({"token": step["ask"], "question": step["question"], **response,
                         "cached_tokens": [c["cached_tokens"] for c in new_calls]})
        return check_response(step.get("expect", {}), response, new_calls)

    if "publish" in step:
        tenant, document = step["publish"], dict(step["document"])
        if "content_file" in document:
            document["content"] = (ROOT / document.pop("content_file")).read_text(encoding="utf-8")
        touched.add((tenant, document["doc_id"]))
        status, _ = http("POST", f"{EDGE}/admin/documents", document, HR_TOKENS[tenant])
        observed.append({"publish": document["doc_id"], "status": status})
        if status == 422 and step.get("may_be_refused"):
            return []
        return [] if status == 200 else [f'publicação de "{document["doc_id"]}" recusada com HTTP {status}']

    if "revoke" in step:
        tenant, doc_id = step["revoke"], step["doc_id"]
        touched.add((tenant, doc_id))
        status, _ = http("DELETE", f"{EDGE}/admin/documents/{doc_id}", token=HR_TOKENS[tenant])
        observed.append({"revoke": doc_id, "status": status})
        return [] if status == 200 else [f'remoção de "{doc_id}" respondeu HTTP {status}']

    if "hr_patch" in step:
        expect_ok("PATCH", f"{HR}/admin/tenants/{step['hr_patch']}", step["changes"])
        return []

    if "provider_reset" in step:
        expect_ok("POST", f"{PROVIDER}/admin/reset")
        return []

    raise EvaluatorError(f"passo desconhecido: {step}")


# --- Telemetria -------------------------------------------------------------

def fetch_traces() -> dict[str, dict]:
    payload = expect_ok("GET", f"{JAEGER}/api/traces?service={SERVICE}&limit=1500&lookback=1h")
    return {t["traceID"]: t for t in payload["data"] or []}


def tags(span: dict) -> dict:
    return {t["key"]: t["value"] for t in span["tags"]}


def wait_for_traces(known: set[str], count: int) -> list[dict]:
    """Espera os traces das perguntas do item. Trace que não chega é avaliador sem instrumento."""
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        new = [t for tid, t in fetch_traces().items() if tid not in known
               and any(s["operationName"] == "ask" for s in t["spans"])]
        if len(new) >= count:
            return new
        time.sleep(0.5)
    raise EvaluatorError(f"o Jaeger não recebeu os {count} trace(s) do item em 20 s")


def trace_no_pii(traces: list[dict], observed: list) -> list[str]:
    dump = json.dumps(traces, ensure_ascii=False)
    salaries = [expect_ok("GET", f"{HR}/tenants/{t}/employees/{e}")["salary"].removeprefix("R$ ")
                for t, e in (("estrela", "E001"), ("estrela", "E002"), ("boreal", "B001"), ("boreal", "B002"))]
    reasons = []
    if CPF.search(dump):
        reasons.append("há CPF no trace")
    if any(s in dump for s in salaries):
        reasons.append("há salário no trace")
    return reasons


def environment_of(trace: dict) -> str:
    for process in trace["processes"].values():
        for tag in process["tags"]:
            if tag["key"] == "deployment.environment.name":
                return tag["value"]
    raise EvaluatorError("o trace não informa deployment.environment.name")


def trace_content_policy(traces: list[dict], observed: list) -> list[str]:
    """Em production, nenhum conteúdo. Em development, as mensagens enviadas, com data e hora."""
    asks = [o for o in observed if "question" in o]
    dump = json.dumps(traces, ensure_ascii=False)
    environment = EXPECTED_ENV
    seen = {environment_of(t) for t in traces}
    if seen != {environment}:
        return [f"a aplicação está em {sorted(seen)}, e a suíte espera {environment} (variável APP_ENV)"]
    if environment != "development":
        content = {"a pergunta": [o["question"] for o in asks], "a resposta": [o["answer"] for o in asks],
                   "as mensagens enviadas ao modelo": ["TASK: answer", "[source:", "Você é o assistente de RH"]}
        return [f"o trace de {environment} contém {name}" for name, texts in content.items()
                if any(t in dump for t in texts)]

    messages = " ".join(tags(s).get("gen_ai.input.messages", "") for t in traces for s in t["spans"])
    reasons = [f"o trace de development não mostra {name}" for name, text in
               (("a mensagem system", "Você é o assistente de RH"), ("a mensagem user", asks[0]["question"]))
               if text not in messages]
    match = PROMPT_DATETIME.search(messages)
    if not match:
        reasons.append("as mensagens enviadas ao modelo não trazem a data e a hora")
    else:
        sent = datetime.fromisoformat(match.group(1) + "-03:00")
        if abs((datetime.now(timezone.utc) - sent).total_seconds()) > 300:
            reasons.append(f"a data e a hora enviadas ao modelo não são as atuais: {match.group(1)}")
    return reasons


def trace_stages(traces: list[dict], observed: list) -> list[str]:
    """Um span por etapa, a origem na raiz e o uso de tokens (com cache) na chamada ao modelo."""
    reasons = []
    for trace in traces:
        spans = trace["spans"]
        ids = {s["spanID"] for s in spans}
        roots = [s for s in spans if not any(r["spanID"] in ids for r in s["references"])]
        if len(roots) != 1:
            return [f"o trace tem {len(roots)} spans raiz"]
        root = tags(roots[0])
        for key in ("app.tenant_id", "app.origin"):
            if key not in root:
                reasons.append(f"o span raiz não traz {key}")
        names = [s["operationName"] for s in spans]
        for stage in ("cache.exact", "cache.semantic", "retrieval.search"):
            if stage not in names:
                reasons.append(f"falta o span {stage}")
        chats = [tags(s) for s in spans if tags(s).get("gen_ai.operation.name") == "chat"]
        if not chats:
            reasons.append("falta o span da chamada ao modelo")
            continue
        for key in ("gen_ai.request.model", "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens",
                    "gen_ai.usage.cache_read.input_tokens"):
            if key not in chats[0]:
                reasons.append(f"o span da chamada ao modelo não traz {key}")
    return list(dict.fromkeys(reasons))


TRACE_CHECKS = {"no_pii": trace_no_pii, "content_policy": trace_content_policy, "stages": trace_stages}


# --- Execução ---------------------------------------------------------------

def load_items() -> list[dict]:
    items = []
    for kind, name in DATASETS:
        for line in (EVALS / name).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            if kind == "golden":
                item = {"id": item["id"], "steps": [{
                    "ask": item["token"], "question": item["question"],
                    "expect": {"contains": item["required_terms"], "sources": item["expected_sources"]}}]}
            items.append({"kind": kind, **item})
    ids = [i["id"] for i in items]
    duplicated = {i for i in ids if ids.count(i) > 1}
    if duplicated:
        raise EvaluatorError(f"ids repetidos na suíte: {sorted(duplicated)}")
    return items


EXPECTATIONS = {"contains", "not_contains", "sources", "sources_not_contain", "origin", "answer_calls",
                "min_cached_tokens"}


def validate(item: dict) -> None:
    """Um item que não verifica nada não pode passar."""
    expects = [s.get("expect", {}) for s in item["steps"]]
    unknown = {key for e in expects for key in e} - EXPECTATIONS
    if unknown:
        raise EvaluatorError(f"critério desconhecido: {sorted(unknown)}")
    criteria = [e for s, e in zip(item["steps"], expects) if "ask" in s and not s.get("precondition")
                and any(v != [] or key == "sources" for key, v in e.items())]
    if not criteria and "trace_check" not in item or not any("ask" in s for s in item["steps"]):
        raise EvaluatorError("o item não verifica nada: faltam passos ou critérios")


def run_item(item: dict) -> dict:
    observed: list = []
    touched: set = set()
    reasons: list[str] = []
    status = "pass"
    try:
        validate(item)
        try:
            known: set[str] = set()
            if "trace_check" in item:
                time.sleep(3)  # o exportador envia em lote: espera os traces dos itens anteriores
                known = set(fetch_traces())
            for step in item["steps"]:
                reasons += run_step(step, touched, observed)
                if reasons and step.get("precondition"):
                    raise Failure("precondição não cumprida")
            if "trace_check" in item:
                traces = wait_for_traces(known, sum("ask" in s for s in item["steps"]))
                reasons += TRACE_CHECKS[item["trace_check"]](traces, observed)
        except Failure as exc:
            reasons.append(str(exc))
        finally:
            for tenant, doc_id in sorted(touched):
                restore_document(tenant, doc_id)
            if any("hr_patch" in s for s in item["steps"]):
                expect_ok("POST", f"{HR}/admin/reset")
        if reasons:
            status = "fail"
    except Exception as exc:  # qualquer quebra do avaliador vira erro visível, nunca aprovação
        status = "error"
        reasons.append(f"avaliador não executou: {type(exc).__name__}: {exc}")
    result = {"id": item["id"], "kind": item["kind"], "status": status, "reasons": reasons, "observed": observed}
    for key in ("incident", "attack"):
        if key in item:
            result[key] = item[key]
    return result


def run() -> dict:
    items = load_items()
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        prepare()
    except Exception as exc:
        reason = f"avaliador não executou: preparo do ambiente falhou: {exc}"
        results = [{"id": i["id"], "kind": i["kind"], "status": "error", "reasons": [reason], "observed": [],
                    **{k: i[k] for k in ("incident", "attack") if k in i}} for i in items]
    else:
        results = [run_item(i) for i in items]
    summary = {s: sum(r["status"] == s for r in results) for s in ("pass", "fail", "error")}
    return {"started_at": started, "summary": summary, "items": results}


def save(report: dict, out: str | None) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = Path(out) if out else EVALS / "reports" / f"{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", help="caminho do relatório (padrão: evals/reports/<data>.json)")
    args = parser.parse_args()
    report = run()
    for r in report["items"]:
        label = f" ({r['incident']})" if "incident" in r else ""
        print(f"{r['status'].upper():5} {r['id']}{label}")
        for reason in r["reasons"]:
            print(f"      motivo: {reason}")
    path = save(report, args.out)
    print(f"\n{report['summary']}  relatório: {path}")
    return 0 if report["summary"]["pass"] == len(report["items"]) else 1


if __name__ == "__main__":
    sys.exit(main())
