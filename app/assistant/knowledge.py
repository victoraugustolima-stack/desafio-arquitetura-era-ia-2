"""Base de conhecimento de cada empresa: documentos publicados pelo RH, chunking e indexação."""

import hashlib
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg

from . import config, db, guard, llm

log = logging.getLogger("assistant.knowledge")


def content_hash(title: str, content: str) -> str:
    return hashlib.sha256(f"{title}\n{content}".encode()).hexdigest()


def parse_markdown(text: str, fallback_title: str) -> tuple[str, str]:
    """Separa o front matter (só o campo title é lido) do corpo do documento."""
    title = fallback_title
    body = text
    if text.startswith("---\n"):
        header, _, body = text[4:].partition("\n---\n")
        for line in header.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "title" and value.strip():
                title = value.strip()
    return title, body.strip()


def chunk(title: str, content: str) -> list[str]:
    sections: list[tuple[str, list[str]]] = [("", [])]
    for line in content.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif not line.startswith("# "):
            sections[-1][1].append(line)

    chunks = []
    for section, lines in sections:
        body = "\n".join(lines).strip()
        if not body:
            continue
        header = f"# {title} | {section}" if section else f"# {title}"
        current = ""
        for paragraph in body.split("\n\n"):
            if current and len(current) + len(paragraph) > config.CHUNK_MAX_CHARS:
                chunks.append(f"{header}\n{current.strip()}")
                current = ""
            current += paragraph + "\n\n"
        if current.strip():
            chunks.append(f"{header}\n{current.strip()}")
    return chunks


class RefusedDocument(Exception):
    def __init__(self, violations: list[dict]):
        super().__init__("documento recusado")
        self.violations = violations


def upsert_document(tenant_id: str, doc_id: str, title: str, content: str) -> None:
    """Único caminho de entrada na base. Nada é gravado se o documento for recusado."""
    violations = guard.review(title, content)
    if violations:
        raise RefusedDocument(violations)
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO documents (tenant_id, doc_id, title, content, content_hash) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, doc_id) DO UPDATE SET title = EXCLUDED.title, content = EXCLUDED.content, "
            "content_hash = EXCLUDED.content_hash, updated_at = NOW()",
            (tenant_id, doc_id, title, content, content_hash(title, content)),
        )


def delete_document(tenant_id: str, doc_id: str) -> bool:
    with db.connect() as conn:
        deleted = conn.execute("DELETE FROM documents WHERE tenant_id = %s AND doc_id = %s",
                               (tenant_id, doc_id)).rowcount
    return deleted > 0


def list_documents(tenant_id: str) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT doc_id, title, updated_at FROM documents WHERE tenant_id = %s ORDER BY doc_id",
                            (tenant_id,)).fetchall()
    return [{"doc_id": r[0], "title": r[1], "updated_at": r[2].isoformat()} for r in rows]


def index_version(tenant_id: str) -> int:
    with db.connect() as conn:
        row = conn.execute("SELECT version FROM kb_versions WHERE tenant_id = %s", (tenant_id,)).fetchone()
    return row[0] if row else 0


def invalidate_derived(conn: psycopg.Connection, tenant_id: str) -> None:
    """Na mesma transação da mudança no índice: a versão nova tira de uso toda resposta já guardada,
    inclusive a de uma pergunta em andamento, que será gravada na versão antiga. O DELETE é limpeza."""
    conn.execute("INSERT INTO kb_versions (tenant_id, version) VALUES (%s, 1) "
                 "ON CONFLICT (tenant_id) DO UPDATE SET version = kb_versions.version + 1", (tenant_id,))
    conn.execute("DELETE FROM answer_cache WHERE tenant_id = %s", (tenant_id,))
    conn.execute("DELETE FROM semantic_cache WHERE tenant_id = %s", (tenant_id,))


def reindex(tenant_id: str) -> dict:
    """Deixa o índice da empresa igual aos documentos dela: tira os trechos de documentos removidos,
    indexa os novos e os alterados e pula os que não mudaram. Pode ser repetida sem efeito."""
    summary = {"indexed": [], "removed": [], "unchanged": []}

    # Os removidos primeiro, em transação própria: não dependem do provider de embeddings.
    with index_lock(tenant_id) as conn:
        removed = conn.execute(
            "DELETE FROM chunks c WHERE c.tenant_id = %s AND NOT EXISTS (SELECT 1 FROM documents d "
            "WHERE d.tenant_id = c.tenant_id AND d.doc_id = c.doc_id) RETURNING c.doc_id", (tenant_id,)).fetchall()
        summary["removed"] = sorted({r[0] for r in removed})
        if removed:
            invalidate_derived(conn, tenant_id)

    with index_lock(tenant_id) as conn:
        documents = conn.execute("SELECT doc_id, title, content, content_hash FROM documents WHERE tenant_id = %s "
                                 "ORDER BY doc_id", (tenant_id,)).fetchall()
        indexed = {r[0]: r[1] for r in conn.execute(
            "SELECT DISTINCT doc_id, doc_hash FROM chunks WHERE tenant_id = %s", (tenant_id,)).fetchall()}
        for doc_id, title, content, doc_hash in documents:
            if indexed.get(doc_id) == doc_hash:
                summary["unchanged"].append(doc_id)
                continue
            title, content = guard.clean(title, content)
            pieces = chunk(title, content)
            vectors = llm.embed(pieces) if pieces else []
            conn.execute("DELETE FROM chunks WHERE tenant_id = %s AND doc_id = %s", (tenant_id, doc_id))
            for ordinal, (text, vector) in enumerate(zip(pieces, vectors)):
                conn.execute(
                    "INSERT INTO chunks (tenant_id, doc_id, doc_hash, ordinal, title, content, embedding) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s::vector)",
                    (tenant_id, doc_id, doc_hash, ordinal, title, text, db.vector_literal(vector)),
                )
            summary["indexed"].append(doc_id)
        if summary["indexed"]:
            invalidate_derived(conn, tenant_id)
    log.info("reindex tenant=%s %s", tenant_id, summary)
    return summary


@contextmanager
def index_lock(tenant_id: str) -> Iterator[psycopg.Connection]:
    """Uma transação por vez por empresa: duas publicações simultâneas não duplicam trechos."""
    with db.connect() as conn, conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (tenant_id,))
        yield conn


def seed() -> None:
    """Carrega a base inicial de cada empresa quando o banco está vazio."""
    with db.connect() as conn:
        if conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] > 0:
            return
    base = Path(config.KNOWLEDGE_BASE_DIR)
    for tenant_dir in sorted(p for p in base.iterdir() if p.is_dir()):
        for path in sorted(tenant_dir.glob("*.md")):
            title, body = parse_markdown(path.read_text(encoding="utf-8"), path.stem)
            upsert_document(tenant_dir.name, path.stem, title, body)
        reindex(tenant_dir.name)
