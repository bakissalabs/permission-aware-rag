"""Incremental ingestion: a change in the source reaches search at the next run, nothing more."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from permission_aware_rag import db
from permission_aware_rag.corpus import files
from permission_aware_rag.corpus.people import INTERN, SALES_REP
from permission_aware_rag.ingest import ingest
from permission_aware_rag.models import HashEmbedder
from permission_aware_rag.search import IndexMismatchError, readable_documents, search

PRICES = "sales-prices-fr-v4"


def edit_json(path: Path, change: Callable[[dict[str, Any]], None]) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def set_document(corpus: Path, doc_id: str, **fields: Any) -> None:
    def change(index: dict[str, Any]) -> None:
        entry = next(d for d in index["documents"] if d["id"] == doc_id)
        entry.update(fields)

    edit_json(corpus / files.INDEX, change)


def hit_ids(conn: db.Connection, user_id: str, question: str) -> set[str]:
    return {h.document_id for h in search(conn, user_id, question, HashEmbedder(), k=50)}


class FailingEmbedder(HashEmbedder):
    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        raise RuntimeError("model server down")


class OtherEmbedder(HashEmbedder):
    model = "hash-other"


class OtherFailingEmbedder(FailingEmbedder):
    model = "hash-other"


def test_second_run_changes_nothing(indexed: db.Connection, source: files.Source) -> None:
    report = ingest(indexed, source, HashEmbedder())
    assert report.unchanged == len(source.documents)
    assert (report.chunks_written, report.chunks_embedded) == (0, 0)
    assert not report.added
    assert not report.edited
    assert not report.rights_changed
    assert not report.removed


def test_removed_right_disappears_at_next_ingestion(
    indexed: db.Connection, corpus_copy: Path
) -> None:
    question = "grille tarifaire v4 prix module Route"
    assert PRICES in hit_ids(indexed, SALES_REP, question)

    set_document(corpus_copy, PRICES, teams=["finance"])
    report = ingest(indexed, files.read(corpus_copy), HashEmbedder())

    assert report.rights_changed == [PRICES]
    assert (report.chunks_written, report.chunks_embedded) == (0, 0)  # no reindexing
    assert PRICES not in hit_ids(indexed, SALES_REP, question)
    assert PRICES not in readable_documents(indexed, SALES_REP)


def test_raised_level_disappears_at_next_ingestion(
    indexed: db.Connection, corpus_copy: Path
) -> None:
    assert "sales-playbook" in readable_documents(indexed, INTERN)
    set_document(corpus_copy, "sales-playbook", level=2)
    ingest(indexed, files.read(corpus_copy), HashEmbedder())
    assert "sales-playbook" not in readable_documents(indexed, INTERN)
    assert "sales-playbook" not in hit_ids(indexed, INTERN, "playbook commercial remises")


def test_person_leaving_a_team_loses_its_documents(
    indexed: db.Connection, corpus_copy: Path, source: files.Source
) -> None:
    sales_only = {d.id for d in source.documents if d.teams == ("sales",)}
    assert sales_only <= readable_documents(indexed, SALES_REP)

    def leave_sales(directory: dict[str, Any]) -> None:
        user = next(u for u in directory["users"] if u["id"] == SALES_REP)
        user["teams"] = ["staff"]

    edit_json(corpus_copy / files.DIRECTORY, leave_sales)
    report = ingest(indexed, files.read(corpus_copy), HashEmbedder())

    assert report.chunks_embedded == 0
    assert not sales_only & readable_documents(indexed, SALES_REP)


def test_person_removed_from_directory_gets_nothing(
    indexed: db.Connection, corpus_copy: Path
) -> None:
    edit_json(
        corpus_copy / files.DIRECTORY,
        lambda d: d.update(users=[u for u in d["users"] if u["id"] != SALES_REP]),
    )
    ingest(indexed, files.read(corpus_copy), HashEmbedder())
    assert readable_documents(indexed, SALES_REP) == set()


def test_edited_document_is_the_only_one_reembedded(
    indexed: db.Connection, corpus_copy: Path
) -> None:
    path = corpus_copy / files.document_path("hr-leave-fr-v2")
    path.write_text(
        path.read_text(encoding="utf-8").replace("27 jours ouvrés", "28 jours ouvrés"),
        encoding="utf-8",
    )
    report = ingest(indexed, files.read(corpus_copy), HashEmbedder())

    assert report.edited == ["hr-leave-fr-v2"]
    assert report.chunks_written == report.chunks_embedded == 1
    hits = search(indexed, INTERN, "28 jours ouvrés congés", HashEmbedder())
    assert "28 jours ouvrés" in hits[0].text


def test_removed_document_disappears(indexed: db.Connection, corpus_copy: Path) -> None:
    edit_json(
        corpus_copy / files.INDEX,
        lambda d: d.update(documents=[e for e in d["documents"] if e["id"] != "sales-playbook"]),
    )
    report = ingest(indexed, files.read(corpus_copy), HashEmbedder())
    assert report.removed == ["sales-playbook"]
    count = indexed.execute("SELECT count(*) AS n FROM chunks WHERE document_id = 'sales-playbook'")
    assert count.fetchone() == {"n": 0}


def test_rights_apply_even_when_the_model_is_down(
    indexed: db.Connection, corpus_copy: Path
) -> None:
    set_document(corpus_copy, PRICES, teams=["finance"])
    path = corpus_copy / files.document_path("hr-leave-fr-v2")
    path.write_text(path.read_text(encoding="utf-8") + "\nNouveau paragraphe.\n", "utf-8")

    with pytest.raises(RuntimeError, match="model server down"):
        ingest(indexed, files.read(corpus_copy), FailingEmbedder())

    indexed.rollback()
    assert PRICES not in readable_documents(indexed, SALES_REP)
    hits = search(indexed, INTERN, "nouveau paragraphe congés", HashEmbedder(), k=50)
    assert not any("Nouveau paragraphe" in h.text for h in hits)


def test_widened_rights_wait_for_the_new_text(indexed: db.Connection, corpus_copy: Path) -> None:
    salaries = "hr-salary-grid-2026"
    assert salaries not in readable_documents(indexed, INTERN)
    set_document(corpus_copy, salaries, teams=["staff"], level=1)
    path = corpus_copy / files.document_path(salaries)
    path.write_text("# Grille des salaires 2026\n\nPubliée sans les montants.\n", "utf-8")

    with pytest.raises(RuntimeError, match="model server down"):
        ingest(indexed, files.read(corpus_copy), FailingEmbedder())
    indexed.rollback()
    assert salaries not in readable_documents(indexed, INTERN)

    report = ingest(indexed, files.read(corpus_copy), HashEmbedder())
    assert report.edited == [salaries]
    assert salaries in readable_documents(indexed, INTERN)
    hits = search(indexed, INTERN, "grille des salaires 2026", HashEmbedder(), k=50)
    assert [h.text for h in hits if h.document_id == salaries] == [
        "Grille des salaires 2026\n\nPubliée sans les montants."
    ]


def test_new_model_reembeds_everything_and_old_queries_are_refused(
    indexed: db.Connection, source: files.Source
) -> None:
    report = ingest(indexed, source, OtherEmbedder())
    chunks = indexed.execute("SELECT count(*) AS n FROM chunks").fetchone()
    indexed.commit()
    assert chunks is not None
    assert report.chunks_embedded == chunks["n"]
    with pytest.raises(IndexMismatchError):
        search(indexed, INTERN, "congés", HashEmbedder())
    assert search(indexed, INTERN, "congés", OtherEmbedder())


def test_search_ignores_vectors_of_another_model(indexed: db.Connection) -> None:
    indexed.execute(
        "UPDATE chunks SET embedding_model = 'hash-other' WHERE document_id = 'sales-playbook'"
    )
    indexed.commit()
    hits = search(indexed, INTERN, "zzzz qqqq", HashEmbedder(), k=50)
    assert "sales-playbook" not in {h.document_id for h in hits}


def test_ingestion_lock_is_released(indexed: db.Connection, source: files.Source) -> None:
    with pytest.raises(RuntimeError, match="model server down"):
        ingest(indexed, source, OtherFailingEmbedder())
    row = indexed.execute(
        "SELECT count(*) AS n FROM pg_locks WHERE locktype = 'advisory' AND pid = pg_backend_pid()"
    ).fetchone()
    assert row == {"n": 0}
