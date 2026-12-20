"""Hybrid search: vector and full-text rankings fused, on the rows a person may read only.

Both rankings run inside one `as_user` transaction, as `rag_reader`. Row-level security is
applied when the rows are read, so the distance sort, the text ranking and the fusion only ever
see readable chunks: there is no filter after the fact to get wrong, and nothing to leak through
scores or counts.

The vector side is an exact scan. An approximate index (HNSW) would rank before the policy
filters, and return fewer than `k` rows for people who can read little; at this size the exact
scan takes milliseconds. With an HNSW index, turn on `hnsw.iterative_scan`.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date

from permission_aware_rag import db
from permission_aware_rag.lang import language
from permission_aware_rag.models import Embedder, Reranker

TEXT_SEARCH = {"fr": "french", "en": "english"}
"""The Postgres text search configuration for each language of the corpus."""
RRF_K = 60
"""Reciprocal rank fusion constant: score = Σ 1 / (RRF_K + rank)."""

HYBRID = """
WITH dense AS (
    SELECT id, row_number() OVER (ORDER BY embedding <=> %(vector)s::vector, id) AS rank
    FROM chunks
    WHERE embedding_model = %(model)s
    ORDER BY embedding <=> %(vector)s::vector, id
    LIMIT %(pool)s
),
-- Any word of the question may match (OR): a question is not a list of required terms, and
-- requiring them all matches almost nothing. Ranking puts passages with more of them first.
-- Parsed in the question's language only, so that its stop words are dropped, not matched.
query AS (
    SELECT replace(plainto_tsquery(%(config)s::regconfig, %(text)s)::text, '&', '|')::tsquery AS q
),
sparse AS (
    SELECT c.id, row_number() OVER (ORDER BY ts_rank_cd(c.tsv, query.q) DESC, c.id) AS rank
    FROM chunks c, query
    WHERE c.tsv @@ query.q
    ORDER BY rank
    LIMIT %(sparse_pool)s
),
fused AS (
    SELECT id, sum(1.0 / (60 + rank)) AS score  -- 60: RRF_K
    FROM (SELECT * FROM dense UNION ALL SELECT * FROM sparse) ranked
    GROUP BY id
)
SELECT c.id AS chunk_id, c.document_id, c.text, d.title, d.department, d.kind, d.lang,
       d.version, d.status, d.effective, f.score::float8 AS score
FROM fused f
JOIN chunks c ON c.id = f.id
JOIN documents d ON d.id = c.document_id
ORDER BY f.score DESC, c.id
LIMIT %(k)s
"""


@dataclass(frozen=True, slots=True)
class Hit:
    """One retrieved passage and the document it comes from."""

    chunk_id: str
    document_id: str
    title: str
    department: str
    kind: str
    lang: str
    version: int
    status: str
    effective: date
    text: str
    score: float


class IndexMismatchError(RuntimeError):
    """The query embedder is not the one the index was built with."""


def search(  # noqa: PLR0913 - keyword-only tuning knobs
    conn: db.Connection,
    user_id: str,
    query: str,
    embedder: Embedder,
    *,
    k: int = 8,
    pool: int = 50,
    sparse: bool = True,
    reranker: Reranker | None = None,
) -> list[Hit]:
    """The `k` best passages `user_id` may read, best first.

    `pool` candidates are taken from each ranking before fusion; with `sparse` off, from the
    vector ranking only. With a reranker, the fused candidates (still only readable ones) are
    rescored by it.
    """
    vector = db.vector_literal(embedder.embed_query(query))
    limit = pool if reranker else k
    with db.as_user(conn, user_id):
        row = conn.execute("SELECT rag_index_model() AS model").fetchone()
        model = None if row is None else row["model"]
        if model is not None and model != embedder.model:
            raise IndexMismatchError(
                f"index built with {model}, query embedded with {embedder.model}"
            )
        rows = conn.execute(
            HYBRID,
            {
                "vector": vector,
                "model": embedder.model,
                "text": query,
                "config": TEXT_SEARCH[language(query)],
                "pool": pool,
                "sparse_pool": pool if sparse else 0,
                "k": limit,
            },
        ).fetchall()
    hits = [Hit(**row) for row in rows]
    if reranker and hits:
        scores = reranker.rerank(query, [h.text for h in hits])
        hits = [replace(h, score=s) for h, s in zip(hits, scores, strict=True)]
        hits.sort(key=lambda h: (-h.score, h.chunk_id))
    return hits[:k]


def readable_documents(conn: db.Connection, user_id: str) -> set[str]:
    """Ids of every document `user_id` may read, as the database sees it."""
    with db.as_user(conn, user_id):
        return {row["id"] for row in conn.execute("SELECT id FROM documents").fetchall()}
