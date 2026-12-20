"""HTTP API: search and cited answers, as the person a signed token names.

Every request but `/health` carries `Authorization: Bearer <token>`, checked by `auth.verify`.
The API logs in to Postgres as `rag_api`, a role that can only become `rag_reader`; it refuses to
start on a role that would escape row-level security, or without a token secret.

`RAG_DEMO_SIGN_IN=1` turns on `/demo/people` and `/demo/sign-in`, which hand a token to anyone
for any person of the made-up directory. It stands in for the company's sign-in, for the demo
only; it is off by default.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Any, cast

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from permission_aware_rag import auth, db
from permission_aware_rag.answer import answer
from permission_aware_rag.corpus import files
from permission_aware_rag.llm import SPECS, Generator, ModelError, live
from permission_aware_rag.models import Embedder, ModelServerError, embedder
from permission_aware_rag.search import Hit, search

ROOT = Path(__file__).resolve().parents[2]
DIRECTORY = ROOT / files.DEFAULT_DIR / files.DIRECTORY
WEB = ROOT / "web" / "dist"


def demo_sign_in() -> bool:
    """Whether `RAG_DEMO_SIGN_IN` turns on the demo sign-in."""
    return os.environ.get("RAG_DEMO_SIGN_IN", "").lower() in {"1", "true", "yes"}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    """Refuse to serve without a way to check identities, without a usable model, or on a role
    above the policies."""
    auth.secret()
    generator()
    with db.connect(db.api_database_url()) as conn:
        if db.can_bypass_policies(conn):
            raise RuntimeError(
                "the API's database role escapes row-level security; set RAG_API_DATABASE_URL "
                f"to a login that is only a member of {db.READER}, such as {db.API_ROLE}"
            )
    yield


app = FastAPI(title="permission-aware-rag", version="0.1.0", lifespan=lifespan)


def connection() -> Iterator[db.Connection]:
    """One connection per request, as the API's own role."""
    with db.connect(db.api_database_url()) as conn:
        yield conn


@cache
def query_embedder() -> Embedder:
    """The embedder named by `RAG_EMBEDDER`, built once."""
    return embedder()


@cache
def generator() -> Generator:
    """The model named by `RAG_GENERATOR`: `local` (default) or `claude`, built once."""
    name = os.environ.get("RAG_GENERATOR") or "local"
    if name not in SPECS:
        raise ValueError(f"unknown generator {name!r}: use one of {', '.join(SPECS)}")
    return live(SPECS[name])


def current_user(authorization: Annotated[str | None, Header()] = None) -> str:
    """The person a valid bearer token names. Anything else is a 401."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=401,
            detail="bearer token required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return auth.verify(token.strip(), auth.secret())
    except auth.InvalidTokenError as error:
        raise HTTPException(
            status_code=401, detail=str(error), headers={"WWW-Authenticate": "Bearer"}
        ) from error


Conn = Annotated[db.Connection, Depends(connection)]
QueryEmbedder = Annotated[Embedder, Depends(query_embedder)]
Model = Annotated[Generator, Depends(generator)]
User = Annotated[str, Depends(current_user)]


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


def _hit(hit: Hit) -> HitOut:
    return HitOut.model_validate(hit, from_attributes=True)


class CitationOut(BaseModel):
    """A passage the answer cites, by the number it carries in the answer's text."""

    n: int
    passage: HitOut


class AnswerOut(BaseModel):
    """A cited answer, or a refusal and why."""

    question: str
    answered: bool
    text: str
    reason: str | None
    citations: list[CitationOut]
    model: str
    seconds: float


class Question(BaseModel):
    """What the caller asks."""

    question: str = Field(min_length=1, max_length=500)


@app.get("/health")
def health(conn: Conn) -> dict[str, str]:
    """Liveness, database included."""
    conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/search")
def search_documents(
    conn: Conn,
    user: User,
    model: QueryEmbedder,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    k: Annotated[int, Query(ge=1, le=50)] = 8,
) -> list[HitOut]:
    """Best passages for `q` among the documents the caller may read."""
    return [_hit(hit) for hit in search(conn, user, q, model, k=k)]


@app.post("/answer")
def answer_question(
    conn: Conn, user: User, model: QueryEmbedder, llm: Model, body: Question
) -> AnswerOut:
    """Answer from the documents the caller may read, each sentence citing its passages."""
    try:
        result = answer(conn, user, body.question, model, llm)
    except (ModelError, ModelServerError) as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return AnswerOut(
        question=result.question,
        answered=result.answered,
        text=result.text,
        reason=result.reason,
        citations=[CitationOut(n=c.n, passage=_hit(c.hit)) for c in result.citations],
        model=llm.spec.model,
        seconds=result.seconds,
    )


class Person(BaseModel):
    """Someone of the made-up directory, for the demo's user switcher."""

    id: str
    name: str
    title: str
    office: str


class SignIn(BaseModel):
    """Who to sign in as."""

    user: str = Field(min_length=1, max_length=100)


class Token(BaseModel):
    """A bearer token and how long it lasts."""

    token: str
    expires_in: int


@cache
def _people() -> tuple[Person, ...]:
    data = cast(dict[str, Any], json.loads(DIRECTORY.read_text(encoding="utf-8")))
    return tuple(Person.model_validate(u) for u in cast(list[dict[str, Any]], data["users"]))


def _demo_only() -> None:
    if not demo_sign_in():
        raise HTTPException(status_code=404, detail="Not Found")


@app.get("/demo/people", dependencies=[Depends(_demo_only)])
def demo_people() -> list[Person]:
    """Everyone the demo can sign in as."""
    return list(_people())


@app.post("/demo/sign-in", dependencies=[Depends(_demo_only)])
def demo_sign_in_as(body: SignIn) -> Token:
    """A token for a person of the made-up directory. A stand-in for the company's sign-in."""
    if body.user not in {p.id for p in _people()}:
        raise HTTPException(status_code=404, detail="no such person")
    return Token(token=auth.issue(body.user, auth.secret()), expires_in=auth.DEFAULT_TTL)


if WEB.is_dir():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
