.PHONY: setup check lint types test db corpus verify-corpus ingest api

UV := uv run --locked

setup:
	uv sync --locked

## check: everything a pull request must pass
check: lint types verify-corpus test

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

## ingest: index what changed, with the local embedding model
ingest: db
	$(UV) rag ingest

## api: the search API on http://127.0.0.1:8000
api: ingest
	$(UV) uvicorn permission_aware_rag.api:app --reload
