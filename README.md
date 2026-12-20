# permission-aware-rag

Retrieval over company documents that never hands a passage to someone who may not read it.
Permissions are enforced by Postgres row-level security, inside the query that ranks, and fail
closed. Embeddings run on a local model: with the default `RAG_MODEL_URL`, no document leaves
the machine.

Technical demo, no warranty of any kind. The company, people and documents are made up.

## Quick start

Needs Python 3.13, [uv](https://docs.astral.sh/uv/) and Docker.

```sh
make setup     # install dependencies
make check     # lint, types, corpus replay, tests (starts Postgres)
make ingest    # index the corpus with the local embedding model (see Local models)
uv run rag search --user bruno.leroy "prix du module Route"
make api       # GET /search?q=... as the person in the X-User header, on http://127.0.0.1:8000
```

Postgres (with pgvector) listens on `127.0.0.1:55433`; set `DATABASE_URL` (see `.env.example`)
to use another one. `rag ingest --embedder hash` indexes without any model server.

The API has no sign-in: it trusts `X-User`, which stands in for the identity your SSO provides.
It also connects as the role that owns the tables; in production, give it a login role that is
only a member of `rag_reader`, so that no query can run outside the policies.

## How permissions are enforced

Every document has teams and a level (1 internal, 2 team, 3 confidential, 4 executive). A
person may read it when they belong to one of its teams and their clearance is at least its
level. A document with no team is readable by nobody.

- Searches run as `rag_reader`, a role that can only select from `documents` and `chunks`, in a
  transaction where `rag.user_id` names the person. Both end with the transaction.
- The policy on `documents` compares the person's teams and level, looked up in the directory by
  two `SECURITY DEFINER` functions, with the document's. The policy on `chunks` goes through
  `documents`, so rights live in one place.
- No person set, an unknown person, a person with no team: the functions return nothing and the
  policies match no row. Nothing is readable by default.
- The vector ranking, the full-text ranking and their fusion all read through these policies:
  unreadable rows are gone before anything is sorted or scored. There is no post-filter to forget
  and no score or count that hints at a hidden document.
- The vector side is an exact scan. An HNSW index ranks before policies filter and would return
  short lists to people who can read little; at this size the exact scan takes milliseconds.

The tests compare, for each of the 61 people, the set of documents the database returns with
the rule computed in Python, and probe the database directly: the reader cannot see the
directory or the embedding cache, cannot write, and sees zero rows when no person is set.

## Incremental ingestion

`rag ingest` brings the index in line with `data/corpus/` and touches only what changed:

1. **Rights first**, in one transaction with no model call: the directory (people, teams,
   levels) is replaced, deleted documents go, changed rights are updated in place. A removed
   right is gone from search when this commits, even if the model server is down. A document
   whose text also changed keeps the stricter of its old and new rights until its new text is
   indexed, so widening the rights of a redacted document never exposes the old text.
2. **Then content**: new and edited documents are chunked; only passages whose text is not in
   the embedding cache go to the model.

Edit `data/corpus/index.json` (a team removed, a level raised), `directory.json` (someone
leaves a team) or a file under `documents/`, run `rag ingest` again, and the report says what
moved. Vectors are stored with the name of their model; switching models re-embeds everything,
and a query embedded with another model is refused.

## Corpus

`data/corpus/` is Norvane, a made-up fleet telematics company in Lyon and Lisbon: 379 documents
in French and English, written by `rag generate` from a seed.

| Department | What | Shared with |
|---|---|---|
| HR | Leave, remote work and expense policies; onboarding; salary grids; annual reviews; hiring plans | All staff; HR, finance and executives; HR only |
| Sales | Price lists, account plans, discount reviews, weekly pipeline reports, playbook | Sales and finance; sales managers and executives |
| Engineering | Runbooks, postmortems, architecture decisions, on-call rotas; security procedures | Engineering; all staff for minor incidents; security only |
| Direction | Executive committee minutes, acquisition and reorganisation memos, budgets, announcements | Executives; finance; all staff |

Hard cases are there on purpose: tables, policies with an outdated version still around (and an
English summary nobody updated), an announcement that denies what the executive memos plan, a
draft shared with no team, a contractor with no team, and four staff wiki pages that hide
instructions aimed at an assistant (tagged `prompt-injection` in the index).

| File | Content |
|---|---|
| `directory.json` | Teams, levels, and 61 people with their clearance and teams |
| `index.json` | Each document's title, department, language, teams, level, version and status |
| `documents/*.md` | The text, in Markdown |
| `manifest.json` | Generator version, seed, SHA-256 of each file |

Each generator version is frozen: `rag verify` fails if the output of the current version
changes. To depend on the corpus, pin a commit and check the SHA-256 of `manifest.json`
(`1.0.0`: `8d1dd4fffa9466f1e1c32a9d649900fcbdce77eb2ca221469cb192eebf5d97f7`), or regenerate it
with `rag generate --seed 3131`.

## Search

Hybrid: cosine distance on the embeddings and Postgres full-text search (French and English
stemming) each give their 50 best readable passages, fused by reciprocal rank (k = 60).
`rag search --rerank` rescores the fused list with the local reranker. Each hit carries its
document's version, status and date.

## Local models

Embeddings come from [Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)
(Apache-2.0, 1024 dimensions) and reranking from
[Qwen3-Reranker-0.6B](https://huggingface.co/Qwen/Qwen3-Reranker-0.6B), both Q8_0 GGUF, served
by [llama-server](https://github.com/ggml-org/llama.cpp) on `127.0.0.1:8642` under the names
`qwen3-embedding` and `qwen3-reranker`. Any OpenAI-compatible server with `/v1/embeddings`
and `/v1/rerank` works: set `RAG_MODEL_URL`. Indexing the corpus takes about 5 seconds on an
Apple M5 Pro.

The tests use an offline hash embedder, which is enough to check permissions and ingestion; one
test checks the real model and is skipped when no server is running.
