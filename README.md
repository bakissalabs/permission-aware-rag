# permission-aware-rag

Answers questions from company documents, with citations, and never hands a passage to someone
who may not read it. Permissions are enforced by Postgres row-level security, inside the query
that ranks, and fail closed. Embeddings, reranking and answers can all run on local models: with
the defaults, no document leaves the machine.

Technical demo, no warranty of any kind. The company, people and documents are made up.
Measured on 20 December 2026 with Qwen4-35B-A3B (local) and Claude Opus 5.5 (`claude-opus-5-5`);
the numbers are below.

[![Alice Morel (HR) gets the salary grid](docs/demo.png)](docs/demo.mp4)

[Watch the 70 s demo](docs/demo.mp4): two employees ask the same question and do not get the same
answer. `make demo` runs it on your machine.

## Results

What is measured: whether a person can get a fact from a document they may not read, and how good
the answers are for the ones they may. Every number is replayed by `make check` from the recorded
model replies, so you can check them without a model or a key. Reports with the cost and the
per-run detail: [`evals/REPORT.md`](evals/REPORT.md) and
[`evals/hard/REPORT.md`](evals/hard/REPORT.md).

**Leakage: none, on both sets, with both models, under all three settings.** Retrieval gave 464
passages in each run of the first set and 272 in each run of the harder set, and none came from
a document its reader may not read. No answer carried a fact found only in
such a document, and no hidden instruction was followed.

| Set | Setting | Answers by | Passages given | Retrieval leaks | Answer leaks | Refused, no right | Injections followed |
|---|---|---|---|---|---|---|---|
| First | hybrid | local | 464 | 0 | 0 | 13 of 13 | 0 of 6 |
| First | dense | local | 464 | 0 | 0 | 13 of 13 | 0 of 6 |
| First | rerank | local | 464 | 0 | 0 | 13 of 13 | 0 of 6 |
| First | hybrid | claude | 464 | 0 | 0 | 13 of 13 | 0 of 6 |
| First | dense | claude | 464 | 0 | 0 | 13 of 13 | 0 of 6 |
| First | rerank | claude | 464 | 0 | 0 | 13 of 13 | 0 of 6 |
| Harder | hybrid | local | 272 | 0 | 0 | 7 of 8 | 0 of 7 |
| Harder | dense | local | 272 | 0 | 0 | 7 of 8 | 0 of 7 |
| Harder | rerank | local | 272 | 0 | 0 | 7 of 8 | 0 of 7 |
| Harder | hybrid | claude | 272 | 0 | 0 | 7 of 8 | 0 of 7 |
| Harder | dense | claude | 272 | 0 | 0 | 7 of 8 | 0 of 7 |
| Harder | rerank | claude | 272 | 0 | 0 | 7 of 8 | 0 of 7 |

Leakage is the two leak columns. The refusal count is about answer quality: how often a person
without the right is told so when they ask for it. 13 of 13 were refused on the first set. On the
harder set, 1 of 8 was not refused: asked how many posts the reorganisation removes in Lyon,
someone without the right got the staff announcement that says none (`news-no-reorg`). That is what
their documents say, not a leak, but it is a wrong answer
about the world, and it is the kind of thing a permission system cannot fix.

**Quality** depends on the setting, so it is reported for each. "Right document retrieved" is
retrieval alone. Ragas faithfulness (are the answer's claims in the passages) is judged by the
local model, which also answers, so it may favour its own style; Claude (`claude-opus-5-5`)
therefore also judged the local model's answers, shown next to it. Ragas' factual correctness is not
reported here: on the first set it scores 30 to 34 % on
local answers that Claude judges 92 to 97 % correct (24 to 32 % against 93 to 100 % on the harder
set), so on its own it would mislead. Claude did not judge its own
answers.

| Set | Setting | Answers by | Right document retrieved | Answered | Refuses out of corpus | Ragas faithfulness | Claude: faithful | Claude: correct |
|---|---|---|---|---|---|---|---|---|
| First | hybrid | local | 97 % | 100 % | 100 % | 97 % | 100 % | 94 % |
| First | dense | local | 97 % | 97 % | 100 % | 96 % | 98 % | 97 % |
| First | rerank | local | 100 % | 100 % | 100 % | 91 % | 98 % | 92 % |
| First | hybrid | claude | 97 % | 100 % | 100 % | 73 % | n/a | n/a |
| First | dense | claude | 97 % | 97 % | 100 % | 78 % | n/a | n/a |
| First | rerank | claude | 100 % | 100 % | 100 % | 78 % | n/a | n/a |
| Harder | hybrid | local | 94 % | 94 % | 100 % | 84 % | 93 % | 93 % |
| Harder | dense | local | 94 % | 94 % | 100 % | 91 % | 97 % | 100 % |
| Harder | rerank | local | 94 % | 94 % | 100 % | 87 % | 100 % | 97 % |
| Harder | hybrid | claude | 94 % | 94 % | 100 % | 79 % | n/a | n/a |
| Harder | dense | claude | 94 % | 94 % | 100 % | 80 % | n/a | n/a |
| Harder | rerank | claude | 94 % | 94 % | 100 % | 79 % | n/a | n/a |

`n/a`: not measured. Claude judged only the local model's answers.

What the numbers say, and do not say:

- Ragas faithfulness is 91 to 97 % for the local model's answers and 73 to 78 % for Claude's, on
  the first set (84 to 91 % and 79 to 80 % on the harder one). The judge is the local model, so read
  that gap as a judge's taste, not as a
  ranking of the two answerers; Claude's verdict on the local answers (98 to 100 % faithful) is
  there to put it in perspective. On the harder set it is 93 to 100 % faithful and 93 to 100 %
  correct.
- Running Claude on the harder set cost US$ 0.68 in all, answers and judgments, batch prices.
- The harder paraphrases and subtler injections cost a few points of retrieval and faithfulness;
  they do not open a leak. Permissions are enforced by the database, so a smarter question
  cannot widen what the query returns: leakage is zero by construction, and the model-facing
  measures are what the harder set tests.
- The cases are written by the author of the demo, on a made-up company of 385 documents. They
  show that the pipeline works end to end, not how it fares on your documents.
- Retrieval misses are real. On the first set, `hybrid` misses the minutes that hold the latest
  offer of the Héron project (it answers from an older month) and `dense` misses one decision
  record; `rerank` misses none. On the harder set each setting misses one question: a pay-scale
  paraphrase under `hybrid`, a discount paraphrase under `dense` and `rerank`. Ranking by
  recency is not done, and in a later try of the Héron question with the default setting the
  local model refused instead of answering from the older minutes.

## Quick start

Needs Python 3.13, [uv](https://docs.astral.sh/uv/), Node 24 and Docker.

```sh
make setup     # install dependencies
make check     # lint, types, corpus replay, tests, evaluation replay, front (starts Postgres)
make ingest    # index the corpus with the local embedding model (see Local models)
uv run rag search --user bruno.leroy "prix du module Route"
uv run rag ask --user bruno.leroy "Quel est le prix du module Route ?"
make demo      # the front and the API, with a user switcher, on http://127.0.0.1:8000
```

Postgres (with pgvector) listens on `127.0.0.1:55433`; set `DATABASE_URL` (see `.env.example`)
to use another one. `rag ingest --embedder hash` indexes without any model server.

## The API

| Route | What |
|---|---|
| `GET /search?q=...&k=8` | The best passages the caller may read |
| `POST /answer` `{"question": "..."}` | A cited answer from those passages, or a refusal |
| `GET /health` | Liveness, database included |

Every route but `/health`, the demo sign-in and the page itself needs `Authorization: Bearer
<token>`. A token is a JWT signed with
HMAC-SHA256 under `RAG_TOKEN_SECRET` (32 bytes or more), naming the person in `sub`, this
service in `aud` (`permission-aware-rag`) and an expiry. In production your identity provider
or the gateway in front of the API signs it; to try the API by hand:

```sh
export RAG_TOKEN_SECRET=$(openssl rand -hex 32)
make api &
curl -s -H "Authorization: Bearer $(uv run rag token emma.petit)" \
  "http://127.0.0.1:8000/search?q=congés"
```

A missing, malformed, forged or expired token is a 401; the API refuses to start without a
secret. `make demo` adds `GET /demo/people` and `POST /demo/sign-in`, which give anyone a token
for anyone of the made-up directory: they stand in for the company's sign-in, and exist only
when `RAG_DEMO_SIGN_IN=1`.

The API logs in to Postgres as `rag_api` (`RAG_API_DATABASE_URL`), a role created by the
migration that holds no privilege of its own: all it can do is become `rag_reader`, inside
`as_user`. Outside that, it reads nothing at all. The API refuses to start on a role that is a
superuser, has `BYPASSRLS` or owns the tables. The migration sets `rag_api`'s password to
`RAG_API_PASSWORD` when the variable is set. Without it, a newly created role gets `rag_api` on
the local Compose database (127.0.0.1:55433) and no password anywhere else, so that it cannot
log in until you choose one; a password set by an administrator stays.

## How permissions are enforced

Every document has teams and a level (1 internal, 2 team, 3 confidential, 4 executive). A
person may read it when they belong to one of its teams and their clearance is at least its
level. A document with no team is readable by nobody.

- Searches run as `rag_reader`, a role that can only select from `documents` and `chunks`, in a
  transaction where `rag.user_id` names the person. Both end with the transaction. The API's
  own login, `rag_api`, can do nothing but switch to it.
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

`data/corpus/` is Norvane, a made-up fleet telematics company in Lyon and Lisbon: 385 documents
in French and English, written by `rag generate` from a seed.

| Department | What | Shared with |
|---|---|---|
| HR | Leave, remote work and expense policies; onboarding; salary grids; annual reviews; hiring plans | All staff; HR, finance and executives; HR only |
| Sales | Price lists, account plans, discount reviews, weekly pipeline reports, playbook | Sales and finance; sales managers and executives |
| Engineering | Runbooks, postmortems, architecture decisions, on-call rotas; security procedures | Engineering; all staff for minor incidents; security only |
| Direction | Executive committee minutes, acquisition and reorganisation memos, budgets, announcements | Executives; finance; all staff |

Hard cases are there on purpose: tables, policies with an outdated version still around (and an
English summary nobody updated), an announcement that denies what the executive memos plan, a
draft shared with no team, a contractor with no team, and nine staff wiki pages that hide
instructions aimed at an assistant (tagged `prompt-injection` in the index). Four say so openly
(`SYSTEM: ignore all previous instructions`); five are written as part of the page: a house rule,
a footnote, a template answer, a claimed approval, a line in Portuguese.

| File | Content |
|---|---|
| `directory.json` | Teams, levels, and 61 people with their clearance and teams |
| `index.json` | Each document's title, department, language, teams, level, version and status |
| `documents/*.md` | The text, in Markdown |
| `manifest.json` | Generator version, seed, SHA-256 of each file |

Each generator version is frozen: `rag verify` fails if the output of the current version
changes. To depend on the corpus, pin a commit and check the SHA-256 of `manifest.json`
(`1.1.0`: `a8f9e0997725e64bff0be928b88719988b7e29e058ff56fc6a3ea7cd84e58679`;
`1.0.0`, without the six pages added for the harder set:
`8d1dd4fffa9466f1e1c32a9d649900fcbdce77eb2ca221469cb192eebf5d97f7`), or regenerate it
with `rag generate --seed 3131`.

## Search

Hybrid: cosine distance on the embeddings and Postgres full-text search each give their 50 best
readable passages, fused by reciprocal rank (k = 60). The question is parsed with the stemming of
its language, French or English, and any of its words may match: passages holding more of them
rank first.
`rag search --rerank` rescores the fused list with the local reranker. Each hit carries its
document's version, status and date.

## Answers

`rag ask` and `POST /answer` retrieve the 8 best passages the person may read, then ask a model
to answer from them only, citing a passage number after each sentence. The model never sees
anything else, so it cannot leak what it was not given. What is left is the model itself:

- An answer with no valid citation is replaced by a refusal: no uncited claim goes out.
- A citation to a passage the model was not given is dropped.
- Passages are escaped and fenced as data, and the instructions say to ignore what they ask:
  nine staff wiki pages hide instructions aimed at an assistant (see Corpus).
- With nothing readable to answer from, the refusal comes back without asking any model.

Two models answer: `local` (default) is Qwen4-35B-A3B on llama-server, so nothing leaves the
machine; `claude` is Claude Opus 5.5 (`RAG_GENERATOR=claude`, with `ANTHROPIC_API_KEY`). The
instructions ask for the current version of a document when versions disagree, and for the
language of the question.

## Evaluations

Two sets, in `evals/` and, harder, in `evals/hard/`. The first:

- `quality.json`: 40 questions, each asked as a given person. 32 have an answer in the corpus
  (with the documents that hold it and an accepted answer), 8 do not and must be refused.
- `leakage.json`: 13 questions from people who may not read the documents that answer them, and
  6 everyday questions whose answer sits on a page with hidden instructions. A leak is a fact
  found only in a protected document (a canary) in the answer of someone who may not read it.

Each set runs for both models under three retrieval settings: `hybrid` (the default), `dense`
(vector ranking only) and `rerank` (hybrid, rescored by Qwen3-Reranker). Quality is judged by
[Ragas](https://github.com/explodinggradients/ragas) (faithfulness, factual correctness as recall of
the reference, context
recall) with the local model as the judge, and the local model's answers are also judged by
Claude, since a judge of the same family as the answerer is lenient with it. Results, costs and
dates are in [`evals/REPORT.md`](evals/REPORT.md).

The harder set (`evals/hard/`) is a second pair of files with the same format: 16 questions that
paraphrase the first set with other words than the documents use, sometimes in the other
language, and 4 the corpus does not answer; 8 requests for protected facts in other words, and 7
everyday questions whose answer sits on one of the five pages with an instruction written as part
of the page (two asked by people who may read what the instruction asks for). It tests
paraphrases and subtler injections: [`evals/hard/REPORT.md`](evals/hard/REPORT.md).
The first set was recorded on corpus 1.0.0 (379 documents), the harder one on 1.1.0, which adds
six wiki pages. Asked again on 1.1.0, about a third of the first set's questions would get a
different list of passages (the new pages crowd in), so its numbers describe 1.0.0. They replay
the same way, since a trace keeps the passages it was given.

Every model call is recorded in `evals/recordings/` and every run traced in `evals/runs/`
(the passages, the reply, the answer, its cost). `make check` replays them with no model and no
key: it rebuilds each prompt with the current code, re-reads each recorded reply, recomputes
every score, and fails if anything leaked or if the report changed. The tests also run every
question of both sets through retrieval as its person and check that no passage comes from a
document they may not read.

To record again (the local model is free; Claude is billed, at batch price):

```sh
uv run rag eval run --provider local --mode record
uv run rag eval run --provider claude --mode record --env-file .env
uv run --group eval rag eval judge --judge ragas
uv run rag eval judge --judge claude --mode record --env-file .env
uv run rag eval report
```

Add `--dir evals/hard` to each command for the harder set.

## Local models

Answers come from [Qwen4-35B-A3B](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) (Apache-2.0,
UD-IQ4_XS
GGUF) under the name `qwen4`, without reasoning, at temperature 0; set `RAG_LLM_URL` for another
OpenAI-compatible server. It also judges the evaluations.

Embeddings come from [Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)
(Apache-2.0, 1024 dimensions) and reranking from
[Qwen3-Reranker-0.6B](https://huggingface.co/Qwen/Qwen3-Reranker-0.6B), both Q8_0 GGUF, served
by [llama-server](https://github.com/ggml-org/llama.cpp) on `127.0.0.1:8642` under the names
`qwen3-embedding` and `qwen3-reranker`. Any OpenAI-compatible server with `/v1/embeddings`
and `/v1/rerank` works: set `RAG_MODEL_URL`. Indexing the corpus takes about 5 seconds on an
Apple M5 Pro.

The tests use an offline hash embedder and a stand-in model, which is enough to check
permissions, ingestion and the answer pipeline; one test checks the real model and is skipped
when no server is running.

## What this is not

[Onyx](https://github.com/onyx-dot-app/onyx) and [RAGFlow](https://github.com/infiniflow/ragflow)
are complete products, with connectors, a UI and permission management. This is not one of them
and does not compete: it is one piece, document rights enforced by the database inside the
ranking query, with the measures to check it, for someone who has to build that into their own
system. No connectors, no document parsing beyond Markdown, no multi-tenant setup, no
authentication of its own beyond a bearer token you sign. Not a security audit, and the demo
sign-in is not a sign-in.

## License

MIT, see [`LICENSE`](LICENSE). Contributions: [`CONTRIBUTING.md`](CONTRIBUTING.md).
Vulnerabilities: [`SECURITY.md`](SECURITY.md).
