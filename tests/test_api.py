from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from permission_aware_rag import db
from permission_aware_rag.api import app, query_embedder
from permission_aware_rag.corpus.people import CEO, CONTRACTOR, INTERN
from permission_aware_rag.models import HashEmbedder


@pytest.fixture
def client(indexed: db.Connection) -> Iterator[TestClient]:
    app.dependency_overrides[query_embedder] = HashEmbedder
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_search_needs_a_person(client: TestClient) -> None:
    assert client.get("/search", params={"q": "congés"}).status_code == 401
    assert client.get("/search", params={"q": "congés"}, headers={"X-User": ""}).status_code == 401


def test_same_question_different_answers(client: TestClient) -> None:
    question = {"q": "Projet Héron offre indicative", "k": 50}
    ceo = client.get("/search", params=question, headers={"X-User": CEO}).json()
    intern = client.get("/search", params=question, headers={"X-User": INTERN}).json()
    contractor = client.get("/search", params=question, headers={"X-User": CONTRACTOR}).json()
    assert any(hit["document_id"].startswith("exec-minutes-") for hit in ceo)
    assert not any(hit["document_id"].startswith("exec-") for hit in intern)
    assert contractor == []
