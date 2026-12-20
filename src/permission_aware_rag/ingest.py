"""Incremental ingestion: bring the database in line with the source, touching only what changed.

It runs in two steps, so that a permission change never waits on the embedding model:

1. Permissions, in one transaction and with no model call: the directory (people, teams, levels)
   is replaced, documents gone from the source are deleted with their chunks, and the rights of
   every remaining document are updated in place. It commits before anything is embedded.
2. Content: new and edited documents are chunked; only passages whose text is not already in
   the embedding cache go to the model; their chunks are replaced in a second transaction.

An edited document still holds its old text after step 1. Its rights there are the stricter of
old and new (teams in both, the higher level), so a right widened along with a redaction never
opens the unredacted text; the new rights land with the new text in step 2. If the model fails,
step 1 has applied and the edited documents stay under those stricter rights until the next run.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field

from permission_aware_rag import db
from permission_aware_rag.chunking import chunk
from permission_aware_rag.corpus.files import Source
from permission_aware_rag.corpus.model import Document
from permission_aware_rag.models import Embedder


@dataclass(slots=True)
class Report:
    """What an ingestion run changed."""

    added: list[str] = field(default_factory=list[str])
    edited: list[str] = field(default_factory=list[str])
    rights_changed: list[str] = field(default_factory=list[str])
    removed: list[str] = field(default_factory=list[str])
    unchanged: int = 0
    chunks_written: int = 0
    chunks_embedded: int = 0

    def summary(self) -> str:
        """One line for the command line."""
        return (
            f"{len(self.added)} added, {len(self.edited)} edited, "
            f"{len(self.rights_changed)} with new rights, {len(self.removed)} removed, "
            f"{self.unchanged} unchanged; {self.chunks_written} chunks written, "
            f"{self.chunks_embedded} embedded"
        )


def sha256(text: str) -> str:
    """Hex SHA-256 of UTF-8 text."""
    return hashlib.sha256(text.encode()).hexdigest()


def content_hash(document: Document) -> str:
    """Hash of what gets embedded: the title and the body."""
    return sha256(json.dumps([document.title, document.lang, document.body]))


def _rights(document: Document) -> tuple[list[str], int]:
    return sorted(document.teams), document.level


def _metadata(document: Document) -> dict[str, object]:
    return {
        "id": document.id,
        "title": document.title,
        "department": document.department,
        "kind": document.kind,
        "lang": document.lang,
        "series": document.series,
        "version": document.version,
        "status": document.status,
        "effective": document.effective,
        "tags": list(document.tags),
        "teams": sorted(document.teams),
        "level": document.level,
    }


def _sync_permissions(conn: db.Connection, source: Source, report: Report) -> set[str]:
    """Step 1. Returns the ids of documents whose content must be (re)indexed."""
    stored = {row["id"]: row for row in conn.execute("SELECT * FROM documents").fetchall()}
    conn.commit()
    wanted = {d.id: d for d in source.documents}
    with conn.transaction():
        conn.execute("DELETE FROM memberships")
        conn.execute("DELETE FROM users")
        conn.execute("DELETE FROM teams WHERE NOT (id = ANY(%s))", ([t.id for t in source.teams],))
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO teams (id, name) VALUES (%s, %s)"
                " ON CONFLICT (id) DO UPDATE SET name = excluded.name",
                [(t.id, t.name) for t in source.teams],
            )
            cur.executemany(
                "INSERT INTO users (id, name, title, office, level) VALUES (%s, %s, %s, %s, %s)",
                [(u.id, u.name, u.title, u.office, u.level) for u in source.users],
            )
            cur.executemany(
                "INSERT INTO memberships (user_id, team) VALUES (%s, %s)",
                [(u.id, team) for u in source.users for team in u.teams],
            )
        report.removed = sorted(set(stored) - set(wanted))
        conn.execute("DELETE FROM documents WHERE id = ANY(%s)", (report.removed,))

        to_index: set[str] = set()
        for doc_id, document in sorted(wanted.items()):
            row = stored.get(doc_id)
            if row is None:
                to_index.add(doc_id)
                continue
            metadata = _metadata(document)
            current = {key: row[key] for key in metadata if key != "id"}
            new = {key: value for key, value in metadata.items() if key != "id"}
            edited = row["content_sha256"] != content_hash(document)
            if edited:
                metadata["teams"] = sorted(set(row["teams"]) & set(document.teams))
                metadata["level"] = max(row["level"], document.level)
            if current != new:
                conn.execute(
                    "UPDATE documents SET title = %(title)s, department = %(department)s,"
                    " kind = %(kind)s, lang = %(lang)s, series = %(series)s,"
                    " version = %(version)s, status = %(status)s, effective = %(effective)s,"
                    " tags = %(tags)s, teams = %(teams)s, level = %(level)s WHERE id = %(id)s",
                    metadata,
                )
                if (row["teams"], row["level"]) != _rights(document):
                    report.rights_changed.append(doc_id)
            if edited:
                to_index.add(doc_id)
            elif current == new:
                report.unchanged += 1
    return to_index


def _embed(conn: db.Connection, embedder: Embedder, texts: Sequence[str]) -> int:
    """Fill the cache for `texts`; returns how many went to the model."""
    hashes = sorted({sha256(t) for t in texts})
    cached = {
        row["sha256"]
        for row in conn.execute(
            "SELECT sha256 FROM embedding_cache WHERE model = %s AND sha256 = ANY(%s)",
            (embedder.model, hashes),
        ).fetchall()
    }
    conn.commit()  # end the read-only transaction before the model call
    missing = sorted({t for t in texts if sha256(t) not in cached})
    if not missing:
        return 0
    vectors = embedder.embed_documents(missing)
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO embedding_cache (model, sha256, embedding) VALUES (%s, %s, %s::vector)"
            " ON CONFLICT DO NOTHING",
            [
                (embedder.model, sha256(t), db.vector_literal(v))
                for t, v in zip(missing, vectors, strict=True)
            ],
        )
    return len(missing)


def _index_content(
    conn: db.Connection, documents: Sequence[Document], embedder: Embedder, report: Report
) -> None:
    """Step 2: chunk, embed what the cache lacks, replace the chunks of each document."""
    passages = {d.id: chunk(d.title, d.body) for d in documents}
    report.chunks_embedded = _embed(conn, embedder, [p for ps in passages.values() for p in ps])
    with conn.transaction(), conn.cursor() as cur:
        for d in documents:
            metadata = _metadata(d) | {"content_sha256": content_hash(d)}
            cur.execute(
                "INSERT INTO documents (id, title, department, kind, lang, series, version,"
                " status, effective, tags, teams, level, content_sha256) VALUES (%(id)s,"
                " %(title)s, %(department)s, %(kind)s, %(lang)s, %(series)s, %(version)s,"
                " %(status)s, %(effective)s, %(tags)s, %(teams)s, %(level)s, %(content_sha256)s)"
                " ON CONFLICT (id) DO UPDATE SET teams = excluded.teams,"
                " level = excluded.level, content_sha256 = excluded.content_sha256",
                metadata,
            )
            cur.execute("DELETE FROM chunks WHERE document_id = %s", (d.id,))
            cur.executemany(
                "INSERT INTO chunks (id, document_id, ordinal, lang, text, text_sha256,"
                " embedding, embedding_model)"
                " SELECT %s, %s, %s, %s, %s, c.sha256, c.embedding, c.model"
                " FROM embedding_cache c WHERE c.model = %s AND c.sha256 = %s",
                [
                    (f"{d.id}#{n}", d.id, n, d.lang, text, embedder.model, sha256(text))
                    for n, text in enumerate(passages[d.id])
                ],
            )
            report.chunks_written += len(passages[d.id])
        written = conn.execute(
            "SELECT count(*) AS n FROM chunks WHERE document_id = ANY(%s)",
            ([d.id for d in documents],),
        ).fetchone()
        if written is None or written["n"] != report.chunks_written:
            raise RuntimeError("some chunks found no vector in the embedding cache")


def _reembed_other_models(conn: db.Connection, embedder: Embedder, report: Report) -> None:
    """Chunks indexed with another model get this model's vectors, so search compares like."""
    rows = conn.execute(
        "SELECT id, text FROM chunks WHERE embedding_model <> %s", (embedder.model,)
    ).fetchall()
    if not rows:
        conn.commit()
        return
    report.chunks_embedded += _embed(conn, embedder, [r["text"] for r in rows])
    with conn.transaction():
        conn.execute(
            "UPDATE chunks k SET embedding = c.embedding, embedding_model = c.model"
            " FROM embedding_cache c"
            " WHERE c.model = %s AND c.sha256 = k.text_sha256 AND k.embedding_model <> %s",
            (embedder.model, embedder.model),
        )


INGEST_LOCK = "SELECT pg_advisory_lock(hashtext('permission-aware-rag ingest'))"
INGEST_UNLOCK = "SELECT pg_advisory_unlock(hashtext('permission-aware-rag ingest'))"


def ingest(conn: db.Connection, source: Source, embedder: Embedder) -> Report:
    """Apply `source` to the database. See the module docstring for the order of steps.

    Runs one at a time: two interleaved runs could each apply the rights of their own source,
    and an older one committing last would give back a right the newer one removed.
    """
    conn.execute(INGEST_LOCK)
    conn.commit()  # a session lock: it holds across the transactions below
    try:
        return _ingest(conn, source, embedder)
    finally:
        conn.rollback()
        conn.execute(INGEST_UNLOCK)
        conn.commit()


def _ingest(conn: db.Connection, source: Source, embedder: Embedder) -> Report:
    report = Report()
    to_index = _sync_permissions(conn, source, report)
    stored = {
        row["id"]
        for row in conn.execute(
            "SELECT id FROM documents WHERE id = ANY(%s)", (sorted(to_index),)
        ).fetchall()
    }
    conn.commit()
    documents = [d for d in source.documents if d.id in to_index]
    report.added = sorted(d.id for d in documents if d.id not in stored)
    report.edited = sorted(d.id for d in documents if d.id in stored)
    if documents:
        _index_content(conn, documents, embedder, report)
    _reembed_other_models(conn, embedder, report)
    with conn.transaction():
        conn.execute(
            "INSERT INTO settings (key, value) VALUES ('embedding_model', %s)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (embedder.model,),
        )
    return report


def index_model(conn: db.Connection) -> str | None:
    """The embedding model the index was built with, if any."""
    row = conn.execute("SELECT value FROM settings WHERE key = 'embedding_model'").fetchone()
    conn.commit()
    return None if row is None else row["value"]
