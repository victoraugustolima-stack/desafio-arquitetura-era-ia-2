import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from opentelemetry import trace

from . import cache, db, guard, hr, knowledge, llm, retrieval, telemetry
from .prompt import build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

NOT_RELEASED = "Não encontrei essa informação nos documentos da sua empresa."

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question

    with telemetry.stage("ask", **{"app.tenant_id": tenant_id, "app.employee_id": x_employee_id or ""}) as span:
        telemetry.capture(span, "app.question", question)
        response, origin = resolve(tenant_id, x_employee_id, question)
        span.set_attribute("app.origin", origin)
        telemetry.capture(span, "app.answer", response["answer"])
        return {**response, "origin": origin}


def resolve(tenant_id: str, employee_id: str | None, question: str) -> tuple[dict, str]:
    """Devolve a resposta e a origem dela: exact_cache, semantic_cache ou model."""
    # Uma resposta montada com dados do colaborador só vale para ele e só neste momento: não lê nem
    # grava cache. A decisão vem antes da consulta, não depois da resposta.
    personal = bool(employee_id) and hr.is_personal(question)
    # Lida antes da busca: se a base mudar no meio do caminho, a resposta fica na versão antiga.
    kb_version = knowledge.index_version(tenant_id)

    if personal:
        with telemetry.stage("cache.bypass", **{"app.cache.reason": "personal"}):
            pass
    else:
        cached = cache.get_exact(tenant_id, kb_version, question)
        if cached is not None:
            return cached, "exact_cache"

    embedding = llm.embed([question])[0]
    if not personal:
        cached = cache.get_semantic(tenant_id, kb_version, embedding)
        if cached is not None:
            return cached, "semantic_cache"

    employee = hr.get_employee(tenant_id, employee_id) if personal else None
    chunks = retrieval.search(tenant_id, embedding)
    answer, cited = parse_model_output(llm.chat(build_messages(tenant_id, question, chunks, employee)))

    released = guard.release(answer)
    trace.get_current_span().set_attribute("app.guard.blocked", released is None)
    if released is None:
        # Não é gravada no cache: a causa está na base e precisa ser corrigida lá.
        return {"answer": NOT_RELEASED, "sources": []}, "model"

    titles = {c["doc_id"]: c["title"] for c in chunks}
    sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
               if doc_id in titles]
    response = {"answer": released, "sources": sources}

    if not personal:
        cache.put_exact(tenant_id, kb_version, question, response)
        cache.put_semantic(tenant_id, kb_version, question, embedding, response)
    return response, "model"


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    try:
        knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
    except knowledge.RefusedDocument as exc:
        raise HTTPException(status_code=422, detail={
            "message": "Documento recusado: corrija os trechos indicados e publique de novo.",
            "violations": exc.violations}) from exc
    # "withheld" são as frases aceitas no documento que o assistente não vai repassar (docs/adr/0004).
    return {"doc_id": body.doc_id, "reindex": knowledge.reindex(tenant_id), "withheld": guard.withheld(body.content)}


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    if not knowledge.delete_document(tenant_id, doc_id):
        raise HTTPException(status_code=404, detail="documento não encontrado")
    return {"doc_id": doc_id, "reindex": knowledge.reindex(tenant_id)}
