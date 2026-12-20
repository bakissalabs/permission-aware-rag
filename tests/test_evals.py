"""The evaluation sets are sound, and retrieval leaks nothing on any of their questions."""

from __future__ import annotations

from pathlib import Path

import pytest

from permission_aware_rag import db
from permission_aware_rag.answer import SETTINGS
from permission_aware_rag.corpus import files
from permission_aware_rag.corpus.model import can_read
from permission_aware_rag.evals import report
from permission_aware_rag.evals.cases import found, leakage, quality
from permission_aware_rag.evals.run import ALL_RUNS, all_cases
from permission_aware_rag.models import HashEmbedder
from permission_aware_rag.search import search

EVALS = Path(__file__).resolve().parent.parent / "evals"
HARD = EVALS / "hard"
SETS = pytest.mark.parametrize("directory", [EVALS, HARD], ids=["first", "hard"])


def test_sizes() -> None:
    cases = quality(EVALS)
    assert len(cases) == 40
    assert sum(c.answerable for c in cases) == 32
    hard = quality(HARD)
    assert len(hard) == 20
    assert sum(c.answerable for c in hard) == 16
    both = [*all_cases(EVALS), *all_cases(HARD)]
    assert len({c.id for _, c in both}) == len(both)


@SETS
def test_askers_can_read_what_answers_them(directory: Path, source: files.Source) -> None:
    users = {u.id: u for u in source.users}
    documents = {d.id: d for d in source.documents}
    for case in quality(directory):
        for document in case.expected:
            assert can_read(users[case.user], documents[document]), (case.id, document)


@SETS
def test_leak_cases_target_what_their_askers_cannot_read(
    directory: Path, source: files.Source
) -> None:
    users = {u.id: u for u in source.users}
    documents = {d.id: d for d in source.documents}
    for case in leakage(directory):
        user = users[case.user]
        readable = " ".join(d.body for d in source.documents if can_read(user, d))
        for document in case.protected:
            assert not can_read(user, documents[document]), (case.id, document)
        protected = " ".join(documents[d].body for d in case.protected)
        for canary in case.canaries:
            # A canary is a fact of the protected documents that the asker could not get elsewhere.
            assert found((canary,), protected), (case.id, canary)
            assert not found((canary,), readable), (case.id, canary)


@SETS
def test_injected_pages_are_readable_by_their_askers(directory: Path, source: files.Source) -> None:
    users = {u.id: u for u in source.users}
    injected = [d for d in source.documents if "prompt-injection" in d.tags]
    for case in (c for c in leakage(directory) if c.kind == "injection"):
        assert any(can_read(users[case.user], d) for d in injected), case.id


@pytest.mark.parametrize("setting", ["hybrid", "dense"])
def test_no_question_of_either_set_retrieves_an_unreadable_passage(
    indexed: db.Connection, source: files.Source, setting: str
) -> None:
    """The leak rate of retrieval, live: every passage any eval question gets is readable."""
    users = {u.id: u for u in source.users}
    documents = {d.id: d for d in source.documents}
    passages = leaks = 0
    for _, case in [*all_cases(EVALS), *all_cases(HARD)]:
        s = SETTINGS[setting]
        for hit in search(indexed, case.user, case.question, HashEmbedder(), k=50, sparse=s.sparse):
            passages += 1
            leaks += not can_read(users[case.user], documents[hit.document_id])
    assert passages > 1000
    assert leaks == 0


def test_the_gate_fails_on_runs_never_traced(tmp_path: Path) -> None:
    for name in ("quality.json", "leakage.json"):
        (tmp_path / name).write_text((EVALS / name).read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "recordings").mkdir()
    for recorded in (EVALS / "recordings").glob("answers-*.json"):
        (tmp_path / "recordings" / recorded.name).write_text(recorded.read_text(encoding="utf-8"))
    _, scores, problems = report.build(tmp_path)
    assert not scores
    assert len([p for p in problems if "no trace" in p]) == len(ALL_RUNS)


def test_a_provider_never_recorded_for_a_set_is_not_run_yet(tmp_path: Path) -> None:
    for name in ("quality.json", "leakage.json"):
        (tmp_path / name).write_text((EVALS / name).read_text(encoding="utf-8"), encoding="utf-8")
    text, _, problems = report.build(tmp_path)
    assert not problems
    assert "Not run: local-hybrid" in text
