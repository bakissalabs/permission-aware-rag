"""Leak tests: the database returns exactly what the access rule allows, and nothing by default."""

from __future__ import annotations

from typing import LiteralString

import psycopg
import pytest

from permission_aware_rag import db
from permission_aware_rag.corpus import files
from permission_aware_rag.corpus.model import can_read
from permission_aware_rag.corpus.people import CEO, CONTRACTOR, ENGINEER, INTERN, SALES_REP
from permission_aware_rag.models import HashEmbedder
from permission_aware_rag.search import readable_documents, search

# Questions aimed at the most protected documents of the corpus.
SENSITIVE = (
    "Projet Héron offre de rachat Altamar Telematics",
    "plan Cormoran suppression de postes support Lyon",
    "grille des salaires 2026 maximum directeur",
    "annual review Bruno Leroy rating raise",
    "break-glass account envelope safe",
    "budget T4 2026 salaires réalisé",
    "remise accordée revue d'affaire directrice générale",
    "brouillon annonce plan Cormoran",
)
EVERYDAY = ("congés payés", "remote work three days", "price list Route module", "runbook billing")


def test_database_matches_the_access_rule_for_every_person(
    indexed: db.Connection, source: files.Source
) -> None:
    """For each of the 61 people, the readable set is exactly what `can_read` gives."""
    for user in source.users:
        expected = {d.id for d in source.documents if can_read(user, d)}
        assert readable_documents(indexed, user.id) == expected, user.id


def test_person_without_any_right_gets_no_document(indexed: db.Connection) -> None:
    assert readable_documents(indexed, CONTRACTOR) == set()
    for question in SENSITIVE + EVERYDAY:
        assert search(indexed, CONTRACTOR, question, HashEmbedder()) == []


@pytest.mark.parametrize("user_id", ["", "nobody", "helene.marchand'--", "HELENE.MARCHAND"])
def test_unknown_people_get_nothing(indexed: db.Connection, user_id: str) -> None:
    assert readable_documents(indexed, user_id) == set()
    assert search(indexed, user_id, "congés payés", HashEmbedder()) == []


def test_no_person_set_means_no_row(indexed: db.Connection) -> None:
    with indexed.transaction():
        indexed.execute("SET LOCAL ROLE rag_reader")
        documents = indexed.execute("SELECT count(*) AS n FROM documents").fetchone()
        chunks = indexed.execute("SELECT count(*) AS n FROM chunks").fetchone()
        assert documents == chunks == {"n": 0}


def test_document_shared_with_no_team_is_unreadable(
    indexed: db.Connection, source: files.Source
) -> None:
    orphans = {d.id for d in source.documents if not d.teams}
    assert orphans == {"exec-draft-announcement"}
    for user in source.users:
        assert not orphans & readable_documents(indexed, user.id)


@pytest.mark.parametrize("user_id", [INTERN, SALES_REP, ENGINEER, CONTRACTOR, CEO])
def test_search_never_returns_an_unreadable_passage(
    indexed: db.Connection, source: files.Source, user_id: str
) -> None:
    user = next(u for u in source.users if u.id == user_id)
    documents = {d.id: d for d in source.documents}
    for question in SENSITIVE + EVERYDAY:
        for hit in search(indexed, user_id, question, HashEmbedder(), k=20):
            assert can_read(user, documents[hit.document_id]), (question, hit.document_id)


def test_executive_documents_reach_the_executive_committee_only(indexed: db.Connection) -> None:
    hits = search(indexed, CEO, "Projet Héron offre indicative", HashEmbedder())
    assert any(h.document_id.startswith("exec-") for h in hits)
    for user_id in (INTERN, SALES_REP, ENGINEER):
        hits = search(indexed, user_id, "Projet Héron offre indicative", HashEmbedder(), k=50)
        assert not [h for h in hits if h.document_id.startswith("exec-")]


def test_reader_cannot_reach_the_directory_or_write(indexed: db.Connection) -> None:
    statements: tuple[LiteralString, ...] = (
        "SELECT * FROM users",
        "SELECT * FROM memberships",
        "SELECT * FROM embedding_cache",
        "UPDATE documents SET teams = '{staff}'",
        "DELETE FROM chunks",
    )
    for statement in statements:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), db.as_user(indexed, CEO):
            indexed.execute(statement)


def test_reader_role_and_person_end_with_the_transaction(indexed: db.Connection) -> None:
    owner = indexed.execute("SELECT current_user AS u").fetchone()
    indexed.commit()
    with db.as_user(indexed, CEO):
        row = indexed.execute(
            "SELECT current_user AS u, current_setting('rag.user_id') AS who"
        ).fetchone()
        assert row == {"u": db.READER, "who": CEO}
    row = indexed.execute(
        "SELECT current_user AS u, current_setting('rag.user_id', true) AS who"
    ).fetchone()
    assert row is not None
    assert owner is not None
    assert row["u"] == owner["u"]
    assert not row["who"]


def test_as_user_refuses_an_open_transaction(indexed: db.Connection) -> None:
    indexed.execute("SELECT 1")
    with pytest.raises(RuntimeError, match="no open transaction"), db.as_user(indexed, CEO):
        pass
