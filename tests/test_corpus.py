from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from permission_aware_rag import cli
from permission_aware_rag.corpus import files
from permission_aware_rag.corpus.generator import DEFAULT_SEED, GENERATOR_VERSION, Corpus, generate
from permission_aware_rag.corpus.people import CONTRACTOR, PERSONAS

CORPUS = Path(__file__).resolve().parent.parent / "data" / "corpus"


def test_same_seed_same_bytes(corpus: Corpus) -> None:
    assert files.render(generate()) == files.render(corpus)


def test_other_seed_other_corpus(corpus: Corpus) -> None:
    other = generate(DEFAULT_SEED + 1)
    assert files.digest(files.render(other)) != files.digest(files.render(corpus))


def test_committed_corpus_is_the_published_version() -> None:
    assert files.digest(files.render(generate())) == files.PUBLISHED[GENERATOR_VERSION]
    assert cli.main(["verify", "--dir", str(CORPUS)]) == 0


def test_verify_catches_edited_and_extra_files(tmp_path: Path) -> None:
    files.write(generate(), tmp_path)
    assert cli.main(["verify", "--dir", str(tmp_path)]) == 0
    (tmp_path / files.DOCUMENTS / "intruder.md").write_text("# Not generated\n")
    assert cli.main(["verify", "--dir", str(tmp_path)]) == 1
    (tmp_path / files.DOCUMENTS / "intruder.md").unlink()
    (tmp_path / files.document_path("sales-playbook")).write_text("tampered\n")
    assert cli.main(["verify", "--dir", str(tmp_path)]) == 1


def test_shape(corpus: Corpus) -> None:
    assert 300 <= len(corpus.documents) <= 500
    departments = Counter(d.department for d in corpus.documents)
    assert {"hr", "sales", "engineering", "direction"} <= set(departments)
    assert set(Counter(d.lang for d in corpus.documents)) == {"fr", "en"}
    assert {d.level for d in corpus.documents} == {1, 2, 3, 4}
    assert sum("\n|---|" in d.body for d in corpus.documents) >= 50  # tables
    used = {team for d in corpus.documents for team in d.teams}
    assert used == {t.id for t in corpus.teams}


def test_contradicting_versions(corpus: Corpus) -> None:
    series = Counter(d.series for d in corpus.documents if d.series)
    assert sum(n >= 2 for n in series.values()) >= 5
    superseded = {d.series for d in corpus.documents if d.status == "superseded"}
    assert {"leave-policy", "price-list", "remote-work", "salary-grid"} <= superseded


def test_people(corpus: Corpus) -> None:
    ids = [u.id for u in corpus.users]
    assert len(set(ids)) == len(ids)
    assert corpus.users[: len(PERSONAS)] == PERSONAS
    contractor = next(u for u in corpus.users if u.id == CONTRACTOR)
    assert contractor.teams == ()
    assert all("staff" in u.teams for u in corpus.users if u.id != CONTRACTOR)


def test_read_gives_back_the_generated_corpus(corpus: Corpus) -> None:
    source = files.read(CORPUS)
    assert source.documents == corpus.documents
    assert source.users == corpus.users
    assert source.teams == corpus.teams


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("teams", ["staff", "marketing"], "unknown teams"),
        ("level", 5, "unknown level"),
        ("level", True, "unknown level"),
        ("id", "../../etc/passwd", "bad document id"),
        ("lang", "de", "unknown language"),
    ],
)
def test_read_refuses_bad_entries(tmp_path: Path, field: str, value: object, error: str) -> None:
    files.write(generate(), tmp_path)
    index = json.loads((tmp_path / files.INDEX).read_text(encoding="utf-8"))
    index["documents"][0][field] = value
    (tmp_path / files.INDEX).write_text(json.dumps(index), encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        files.read(tmp_path)
