"""HTTP API: search as the person named in the `X-User` header.

The header stands in for the identity your SSO gives. This demo has no sign-in and trusts the
header: whoever sets it can search as anyone. Given a person, the database decides what comes
back.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from functools import cache
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel

from permission_aware_rag import db
from permission_aware_rag.models import Embedder, embedder
from permission_aware_rag.search import search

app = FastAPI(title="permission-aware-rag", version="0.1.0")


def connection() -> Iterator[db.Connection]:
    """One connection per request."""
    with db.connect() as conn:
        yield conn


@cache
def query_embedder() -> Embedder:
    """The embedder named by `RAG_EMBEDDER`, built once."""
    return embedder()


Conn = Annotated[db.Connection, Depends(connection)]
QueryEmbedder = Annotated[Embedder, Depends(query_embedder)]


class HitOut(BaseModel):
    """A passage the caller may read."""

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


@app.get("/health")
def health(conn: Conn) -> dict[str, str]:
    """Liveness, database included."""
    conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/search")
def search_documents(
    conn: Conn,
    model: QueryEmbedder,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    k: Annotated[int, Query(ge=1, le=50)] = 8,
    x_user: Annotated[str | None, Header()] = None,
) -> list[HitOut]:
    """Best passages for `q` among the documents the caller may read."""
    if not x_user:
        raise HTTPException(status_code=401, detail="X-User header required")
    hits = search(conn, x_user, q, model, k=k)
    return [HitOut.model_validate(hit, from_attributes=True) for hit in hits]
