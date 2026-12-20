"""Postgres storage, and the row-level security that decides what each person may retrieve.

Three roles touch the data:

- the owner owns the tables and runs migrations and ingestion; as owner (and, in the Compose
  database, as superuser) it is not subject to row-level security, so it never serves a query;
- `rag_reader` runs every search. It can select from `documents` and `chunks` only, and only
  the rows the policies let through for the person named in the `rag.user_id` setting;
- `rag_api` is the login role of the API. It holds no privilege of its own: it may only switch
  to `rag_reader`, so even a query sent outside `as_user` reads nothing.

The policies fail closed: no setting, an unknown person, a person with no team or a document
shared with no team all give zero rows. Rights live on `documents` alone; the policy on
`chunks` goes through `documents`, so a right removed there hides every chunk at once.
"""

from __future__ import annotations

import os
from collections.abc import Generator
from contextlib import contextmanager

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.pq import TransactionStatus
from psycopg.rows import DictRow, dict_row

DEFAULT_URL = "postgresql://rag:rag@127.0.0.1:55433/rag"
DEFAULT_API_URL = "postgresql://rag_api:rag_api@127.0.0.1:55433/rag"
DEFAULT_API_PASSWORD = "rag_api"  # noqa: S105 - the Compose database, published on 127.0.0.1
API_ROLE = "rag_api"
"""The login role of the API; spelled out in the SQL below."""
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
-- The API logs in as rag_api, which can do nothing but become rag_reader. Its password is set
-- by `migrate`, from RAG_API_PASSWORD.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'rag_api') THEN
        CREATE ROLE rag_api LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOINHERIT;
    END IF;
END $$;
GRANT rag_reader TO rag_api WITH INHERIT FALSE, SET TRUE;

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
-- The model the index was built with, so that a search refuses a query vector from another one.
CREATE OR REPLACE FUNCTION rag_index_model() RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT value FROM public.settings WHERE key = 'embedding_model'
$$;
REVOKE ALL ON FUNCTION rag_user_level(), rag_user_teams(), rag_index_model() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION rag_user_level(), rag_user_teams(), rag_index_model() TO rag_reader;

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


def api_database_url() -> str:
    """`RAG_API_DATABASE_URL`: the API's own login, never the owner's."""
    return os.environ.get("RAG_API_DATABASE_URL") or DEFAULT_API_URL


def connect(url: str | None = None) -> Connection:
    """Open a connection that returns rows as dicts."""
    return psycopg.Connection[DictRow].connect(url or database_url(), row_factory=dict_row)


def migrate(conn: Connection) -> None:
    """Create or update the schema, roles and policies. Safe to run again."""
    with conn.transaction():
        # Roles are cluster-wide: serialize concurrent migrations of sibling databases.
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('permission-aware-rag migrate'))")
        existed = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (API_ROLE,)).fetchone()
        conn.execute(SCHEMA)
        # A password set by an administrator stays, unless RAG_API_PASSWORD says otherwise. The
        # well-known default is only ever given on the local Compose database: elsewhere the role
        # is created without one, and cannot log in until RAG_API_PASSWORD is set.
        default = None if existed or not is_compose(conn) else DEFAULT_API_PASSWORD
        password = os.environ.get("RAG_API_PASSWORD") or default
        if password:
            conn.execute(
                sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                    sql.Identifier(API_ROLE), sql.Literal(password)
                )
            )


def api_password() -> str:
    """The password `migrate` gives `rag_api` on the Compose database."""
    return os.environ.get("RAG_API_PASSWORD") or DEFAULT_API_PASSWORD


def is_compose(conn: Connection) -> bool:
    """Whether `conn` is to the local Compose server: 127.0.0.1 or localhost, port 55433."""
    compose = conninfo_to_dict(DEFAULT_URL)
    return conn.info.host in {"127.0.0.1", "localhost"} and str(conn.info.port) == compose["port"]


def can_bypass_policies(conn: Connection) -> bool:
    """Whether the connected role escapes row-level security: superuser, BYPASSRLS or owner."""
    row = conn.execute(
        "SELECT r.rolsuper OR r.rolbypassrls"
        "       OR pg_has_role(current_user, c.relowner, 'MEMBER') AS bypass"
        " FROM pg_roles r, pg_class c"
        " WHERE r.rolname = current_user AND c.oid = 'public.documents'::regclass"
    ).fetchone()
    conn.rollback()
    return row is None or bool(row["bypass"])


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
