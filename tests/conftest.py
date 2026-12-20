from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from permission_aware_rag import db
from permission_aware_rag.corpus import files
from permission_aware_rag.corpus.generator import Corpus, generate
from permission_aware_rag.ingest import ingest
from permission_aware_rag.models import HashEmbedder

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "data" / "corpus"
TEST_DB = "rag_test"


@pytest.fixture(scope="session")
def corpus() -> Corpus:
    return generate()


@pytest.fixture(scope="session")
def source() -> files.Source:
    return files.read(CORPUS)


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """A scratch database next to the main one, created once."""
    base = db.database_url()
    with psycopg.connect(base, autocommit=True) as admin:
        exists = admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (TEST_DB,))
        if exists.fetchone() is None:
            admin.execute(f"CREATE DATABASE {TEST_DB}")
    return make_conninfo(base, dbname=TEST_DB)


@pytest.fixture
def conn(test_database_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[db.Connection]:
    """A connection to the test database, migrated, empty."""
    monkeypatch.setenv("DATABASE_URL", test_database_url)
    with db.connect() as connection:
        db.migrate(connection)
        connection.execute(
            "TRUNCATE documents, memberships, users, teams, settings, embedding_cache CASCADE"
        )
        connection.commit()
        yield connection


@pytest.fixture
def api_database_url(test_database_url: str, conn: db.Connection) -> str:
    """The test database, as the API's own login role (created by the migration)."""
    return make_conninfo(test_database_url, user=db.API_ROLE, password=db.api_password())


@pytest.fixture
def indexed(conn: db.Connection, source: files.Source) -> db.Connection:
    """The published corpus, indexed from scratch with the offline embedder."""
    ingest(conn, source, HashEmbedder())
    return conn


@pytest.fixture
def corpus_copy(tmp_path: Path) -> Path:
    """A copy of the published corpus to edit, as the source system would."""
    target = tmp_path / "corpus"
    shutil.copytree(CORPUS, target)
    return target
