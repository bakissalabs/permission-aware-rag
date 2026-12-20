"""The API: who asks is proven by a signed token, and it reads the database as `rag_api` only."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

import psycopg
import pytest
from fastapi.testclient import TestClient

from permission_aware_rag import auth, db
from permission_aware_rag.api import app, generator, query_embedder
from permission_aware_rag.corpus.people import CEO, CONTRACTOR, INTERN, SALES_REP
from permission_aware_rag.llm import SPECS, OpenAICompatible, Prompt, Reply, Spec
from permission_aware_rag.models import HashEmbedder

SECRET = "s" * 32


class CitesFirstPassage:
    """A stand-in model: answers with the first passage and cites it."""

    spec: Spec = SPECS["local"]

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, prompts: Mapping[str, Prompt]) -> dict[str, Reply]:
        self.calls += len(prompts)
        return {
            k: Reply('{"answerable": true, "answer": "From the first passage. [1]"}')
            for k in prompts
        }


@pytest.fixture
def model() -> CitesFirstPassage:
    return CitesFirstPassage()


@pytest.fixture
def client(
    indexed: db.Connection,
    api_database_url: str,
    model: CitesFirstPassage,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    monkeypatch.setenv("RAG_TOKEN_SECRET", SECRET)
    monkeypatch.setenv("RAG_API_DATABASE_URL", api_database_url)
    monkeypatch.setenv("RAG_DEMO_SIGN_IN", "1")
    app.dependency_overrides[query_embedder] = HashEmbedder
    app.dependency_overrides[generator] = lambda: model
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def bearer(user_id: str, key: str = SECRET) -> dict[str, str]:
    return {"Authorization": f"Bearer {auth.issue(user_id, key.encode())}"}


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_search_needs_a_valid_token(client: TestClient) -> None:
    question = {"q": "congés"}
    assert client.get("/search", params=question).status_code == 401
    # An X-User header is not an identity.
    assert client.get("/search", params=question, headers={"X-User": CEO}).status_code == 401
    assert client.get("/search", params=question, headers={"Authorization": CEO}).status_code == 401
    forged = bearer(CEO, key="f" * 32)
    assert client.get("/search", params=question, headers=forged).status_code == 401
    expired = {"Authorization": "Bearer " + auth.issue(CEO, SECRET.encode(), ttl=-3600)}
    assert client.get("/search", params=question, headers=expired).status_code == 401
    assert client.post("/answer", json={"question": "congés"}).status_code == 401


def test_same_question_different_answers(client: TestClient) -> None:
    question = {"q": "Projet Héron offre indicative", "k": 50}
    ceo = client.get("/search", params=question, headers=bearer(CEO)).json()
    intern = client.get("/search", params=question, headers=bearer(INTERN)).json()
    contractor = client.get("/search", params=question, headers=bearer(CONTRACTOR)).json()
    assert any(hit["document_id"].startswith("exec-minutes-") for hit in ceo)
    assert not any(hit["document_id"].startswith("exec-") for hit in intern)
    assert contractor == []


def test_answer_cites_a_readable_passage(client: TestClient) -> None:
    body = client.post(
        "/answer", json={"question": "prix du module Route"}, headers=bearer(SALES_REP)
    ).json()
    assert body["answered"] is True
    assert body["text"] == "From the first passage. [1]"
    assert [c["n"] for c in body["citations"]] == [1]
    assert body["citations"][0]["passage"]["document_id"].startswith("sales-")


def test_nothing_readable_means_no_model_call(client: TestClient, model: CitesFirstPassage) -> None:
    body = client.post(
        "/answer", json={"question": "Combien de jours de congés ?"}, headers=bearer(CONTRACTOR)
    ).json()
    assert body == {
        "question": "Combien de jours de congés ?",
        "answered": False,
        "text": "Je ne trouve pas la réponse dans les documents auxquels vous avez accès.",
        "reason": "no_passages",
        "citations": [],
        "model": "qwen4",
        "seconds": 0.0,
    }
    assert model.calls == 0


def test_an_unreachable_model_is_a_bad_gateway(client: TestClient) -> None:
    unreachable = OpenAICompatible(SPECS["local"], base_url="http://127.0.0.1:9/v1")
    unreachable.client = unreachable.client.with_options(max_retries=0, timeout=5)
    app.dependency_overrides[generator] = lambda: unreachable
    response = client.post("/answer", json={"question": "congés payés"}, headers=bearer(CEO))
    assert response.status_code == 502


def test_demo_sign_in(client: TestClient) -> None:
    people = client.get("/demo/people").json()
    assert {p["id"] for p in people} >= {CEO, INTERN, CONTRACTOR}
    token = client.post("/demo/sign-in", json={"user": INTERN}).json()["token"]
    assert auth.verify(token, SECRET.encode()) == INTERN
    assert client.post("/demo/sign-in", json={"user": "nobody"}).status_code == 404


def test_demo_sign_in_is_off_by_default(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("RAG_DEMO_SIGN_IN")
    assert client.get("/demo/people").status_code == 404
    assert client.post("/demo/sign-in", json={"user": INTERN}).status_code == 404


def test_api_role_can_only_become_the_reader(api_database_url: str) -> None:
    with db.connect(api_database_url) as conn:
        assert not db.can_bypass_policies(conn)
        row = conn.execute("SELECT current_user AS u").fetchone()
        assert row == {"u": db.API_ROLE}
        conn.rollback()
        # Outside `as_user`, the login role holds no privilege at all.
        for statement in ("SELECT count(*) FROM documents", "SELECT * FROM users"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)
            conn.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SET ROLE rag")
        conn.rollback()


def test_api_refuses_to_start_above_the_policies(
    indexed: db.Connection, test_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RAG_TOKEN_SECRET", SECRET)
    monkeypatch.setenv("RAG_API_DATABASE_URL", test_database_url)  # the owner
    with pytest.raises(RuntimeError, match="escapes row-level security"), TestClient(app):
        pass


def test_api_refuses_to_start_without_a_secret(
    api_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("RAG_TOKEN_SECRET", raising=False)
    monkeypatch.setenv("RAG_API_DATABASE_URL", api_database_url)
    with pytest.raises(auth.MissingSecretError), TestClient(app):
        pass
