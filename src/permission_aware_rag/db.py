"""Postgres storage, and the row-level security that decides what each person may retrieve.

Two roles touch the data:

- the connecting role owns the tables and runs the ingestion; as owner (and, in the Compose
  database, as superuser) it is not subject to row-level security, so it must never answer a
  search outside `as_user`;
- `rag_reader` runs every search. It can select from `documents` and `chunks` only, and only
  the rows the policies let through for the person named in the `rag.user_id` setting.

The policies fail closed: no setting, an unknown person, a person with no team or a document
shared with no team all give zero rows. Rights live on `documents` alone; the policy on
`chunks` goes through `documents`, so a right removed there hides every chunk at once.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from contextlib import contextmanager

import psycopg
from psycopg.pq import TransactionStatus
from psycopg.rows import DictRow, dict_row

DEFAULT_URL = "postgresql://rag:rag@127.0.0.1:55433/rag"
READER = "rag_reader"
"""The role searches run as; spelled out in the SQL below."""
DIMENSIONS = 1024
"""Width of the `vector(1024)` columns below, and of every embedding."""

type Connection = psycopg.Connection[DictRow]

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'rag_reader') THEN
        CREATE ROLE rag_reader NOLOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT;
    END IF;
END $$;
-- `SET ROLE rag_reader` needs membership unless the connecting role is a superuser.
GRANT rag_reader TO CURRENT_USER WITH INHERIT FALSE, SET TRUE;

CREATE TABLE IF NOT EXISTS teams (
    id   text PRIMARY KEY,
    name text NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id     text PRIMARY KEY,
    name   text NOT NULL,
    title  text NOT NULL,
    office text NOT NULL,
    level  smallint NOT NULL CHECK (level BETWEEN 1 AND 4)
);
CREATE TABLE IF NOT EXISTS memberships (
    user_id text NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    team    text NOT NULL REFERENCES teams (id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, team)
);
CREATE TABLE IF NOT EXISTS documents (
    id             text PRIMARY KEY,
    title          text NOT NULL,
    department     text NOT NULL,
    kind           text NOT NULL,
    lang           text NOT NULL CHECK (lang IN ('fr', 'en')),
    series         text,
    version        integer NOT NULL,
    status         text NOT NULL CHECK (status IN ('current', 'superseded')),
    effective      date NOT NULL,
    tags           text[] NOT NULL,
    teams          text[] NOT NULL,
    level          smallint NOT NULL CHECK (level BETWEEN 1 AND 4),
    content_sha256 text NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id              text PRIMARY KEY,
    document_id     text NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
    ordinal         integer NOT NULL,
    lang            text NOT NULL CHECK (lang IN ('fr', 'en')),
    text            text NOT NULL,
    text_sha256     text NOT NULL,
    tsv             tsvector GENERATED ALWAYS AS (
        to_tsvector(CASE WHEN lang = 'fr' THEN 'french'::regconfig
                         ELSE 'english'::regconfig END, text)
    ) STORED,
    embedding       vector(1024) NOT NULL,
    embedding_model text NOT NULL,
    UNIQUE (document_id, ordinal)
);
CREATE INDEX IF NOT EXISTS chunks_document ON chunks (document_id);
CREATE TABLE IF NOT EXISTS embedding_cache (
    model     text NOT NULL,
    sha256    text NOT NULL,
    embedding vector(1024) NOT NULL,
    PRIMARY KEY (model, sha256)
);
CREATE TABLE IF NOT EXISTS settings (
    key   text PRIMARY KEY,
    value text NOT NULL
);

-- Who is asking: read from a transaction-local setting, resolved against the directory.
-- SECURITY DEFINER so the reader never needs to see the directory tables themselves.
CREATE OR REPLACE FUNCTION rag_user_level() RETURNS smallint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT level FROM public.users
    WHERE id = nullif(current_setting('rag.user_id', true), '')
$$;
CREATE OR REPLACE FUNCTION rag_user_teams() RETURNS text[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT coalesce(array_agg(team ORDER BY team), '{}') FROM public.memberships
    WHERE user_id = nullif(current_setting('rag.user_id', true), '')
$$;
REVOKE ALL ON FUNCTION rag_user_level(), rag_user_teams() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION rag_user_level(), rag_user_teams() TO rag_reader;

-- Row-level security on every table; the reader gets policies on two of them only.
ALTER TABLE teams ENABLE ROW LEVEL SECURITY;
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE embedding_cache ENABLE ROW LEVEL SECURITY;
ALTER TABLE settings ENABLE ROW LEVEL SECURITY;

-- The (SELECT ...) wrappers make Postgres evaluate each function once per query.
DROP POLICY IF EXISTS documents_read ON documents;
CREATE POLICY documents_read ON documents FOR SELECT TO rag_reader
    USING (level <= (SELECT rag_user_level()) AND teams && (SELECT rag_user_teams()));
DROP POLICY IF EXISTS chunks_read ON chunks;
CREATE POLICY chunks_read ON chunks FOR SELECT TO rag_reader
    USING (EXISTS (SELECT 1 FROM documents d WHERE d.id = chunks.document_id));

REVOKE ALL ON teams, users, memberships, documents, chunks, embedding_cache, settings
    FROM rag_reader;
GRANT SELECT ON documents, chunks TO rag_reader;
GRANT USAGE ON SCHEMA public TO rag_reader;
"""


def database_url() -> str:
    """`DATABASE_URL`, or the Compose database on its local port."""
    return os.environ.get("DATABASE_URL") or DEFAULT_URL


def connect(url: str | None = None) -> Connection:
    """Open a connection that returns rows as dicts."""
    return psycopg.Connection[DictRow].connect(url or database_url(), row_factory=dict_row)


def migrate(conn: Connection) -> None:
    """Create or update the schema, roles and policies. Safe to run again."""
    with conn.transaction():
        # Roles are cluster-wide: serialize concurrent migrations of sibling databases.
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('permission-aware-rag migrate'))")
        conn.execute(SCHEMA)


@contextmanager
def as_user(conn: Connection, user_id: str) -> Generator[Connection]:
    """A transaction in which every query runs as `rag_reader` on behalf of `user_id`.

    Both the role and the person are local to the transaction: they end with it, so nothing
    carries over to the next use of the connection. Refuses to start inside an open
    transaction, where `SET LOCAL` would outlive this block.
    """
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise RuntimeError("as_user needs a connection with no open transaction")
    with conn.transaction():
        conn.execute("SET LOCAL ROLE rag_reader")
        conn.execute("SELECT set_config('rag.user_id', %s, true)", (user_id,))
        yield conn


def vector_literal(values: list[float]) -> str:
    """A pgvector text literal."""
    return "[" + ",".join(f"{v:.7g}" for v in values) + "]"
