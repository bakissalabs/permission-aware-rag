.PHONY: setup check lint types test evals web-check web db corpus verify-corpus ingest api demo

UV := uv run --locked

setup:
	uv sync --locked
	npm --prefix web ci --no-audit --no-fund

## check: everything a pull request must pass
check: lint types verify-corpus test evals web-check

lint:
	$(UV) ruff check .
	$(UV) ruff format --check .

types:
	$(UV) pyright

## db: start Postgres with pgvector in Docker (left running)
db:
	docker compose up -d --wait db

test: db
	$(UV) pytest

## corpus: regenerate the synthetic corpus
corpus:
	$(UV) rag generate

verify-corpus:
	$(UV) rag verify

## evals: replay the recorded evaluations; fails on any leak or a stale report
evals:
	$(UV) rag eval report --check
	$(UV) rag eval report --check --dir evals/hard

web-check:
	npm --prefix web run check

## web: build the front, served by the API
web:
	npm --prefix web run build

## ingest: index what changed, with the local embedding model
ingest: db
	$(UV) rag ingest

## api: the API on http://127.0.0.1:8000; needs RAG_TOKEN_SECRET
api: ingest
	$(UV) uvicorn permission_aware_rag.api:app

## demo: the API, the front and the demo sign-in on http://127.0.0.1:8000
demo: ingest web
	RAG_DEMO_SIGN_IN=1 RAG_TOKEN_SECRET="$${RAG_TOKEN_SECRET:-$$(openssl rand -hex 32)}" \
		$(UV) uvicorn permission_aware_rag.api:app
