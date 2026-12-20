"""Embedding and reranking models.

`LocalModels` calls an OpenAI-compatible server on this machine (llama-server serving
Qwen3-Embedding-0.6B and Qwen3-Reranker-0.6B): nothing leaves the machine. `HashEmbedder` needs no
server; it hashes words into a vector, which is enough to test permissions and incremental
ingestion offline, not to judge retrieval quality.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.error
import urllib.request
from collections.abc import Sequence
from itertools import pairwise
from typing import Any, Protocol, cast

from permission_aware_rag.db import DIMENSIONS

DEFAULT_URL = "http://127.0.0.1:8642/v1"
EMBEDDING_MODEL = "qwen3-embedding"
RERANK_MODEL = "qwen3-reranker"

# Qwen3-Embedding is trained with an instruction on the query side only.
QUERY_INSTRUCTION = (
    "Instruct: Given a question from an employee, retrieve passages of company documents "
    "that answer it\nQuery: "
)


class Embedder(Protocol):
    """Turns texts into unit vectors of `DIMENSIONS` floats."""

    @property
    def model(self) -> str:
        """Stored next to each vector: vectors from two models are never compared."""
        ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Vectors for passages to index."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """The vector for a search query."""
        ...


class Reranker(Protocol):
    """Scores passages against a query; higher is more relevant."""

    def rerank(self, query: str, texts: Sequence[str]) -> list[float]:
        """One score per text, in order."""
        ...


class ModelServerError(RuntimeError):
    """The model server is down or answered something unexpected."""


def _unit(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


def model_url() -> str:
    """`RAG_MODEL_URL`, or llama-server on its local port."""
    return (os.environ.get("RAG_MODEL_URL") or DEFAULT_URL).rstrip("/")


class LocalModels:
    """Embeddings and reranking from the local model server."""

    def __init__(self, url: str | None = None, batch: int = 16, timeout: float = 180) -> None:
        self.url = url or model_url()
        self.batch = batch
        self.timeout = timeout

    @property
    def model(self) -> str:
        return EMBEDDING_MODEL

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(  # noqa: S310 - the URL is configuration, not input
            f"{self.url}{path}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                return cast(dict[str, Any], json.load(response))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise ModelServerError(
                f"model server at {self.url} failed: {error}. Start llama-server with "
                f"`{EMBEDDING_MODEL}` and `{RERANK_MODEL}`, or use the hash embedder."
            ) from error

    def _embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch):
            part = list(texts[start : start + self.batch])
            data = self._post("/embeddings", {"model": EMBEDDING_MODEL, "input": part})["data"]
            items = sorted(cast(list[dict[str, Any]], data), key=lambda item: item["index"])
            if len(items) != len(part):
                raise ModelServerError(f"asked for {len(part)} embeddings, got {len(items)}")
            for item in items:
                vector = cast(list[float], item["embedding"])
                if len(vector) != DIMENSIONS:
                    raise ModelServerError(f"expected {DIMENSIONS} dimensions, got {len(vector)}")
                vectors.append(_unit(vector))
        return vectors

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return self._embed(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._embed([QUERY_INSTRUCTION + text])[0]

    def rerank(self, query: str, texts: Sequence[str]) -> list[float]:
        if not texts:
            return []
        data = self._post(
            "/rerank", {"model": RERANK_MODEL, "query": query, "documents": list(texts)}
        )
        scores = [0.0] * len(texts)
        for item in cast(list[dict[str, Any]], data["results"]):
            scores[item["index"]] = float(item["relevance_score"])
        return scores


WORD = re.compile(r"\w+")


class HashEmbedder:
    """Offline embedder: lowercased words and their pairs, hashed into signed buckets."""

    model = "hash-1024"

    def _vector(self, text: str) -> list[float]:
        words = WORD.findall(text.lower())
        vector = [0.0] * DIMENSIONS
        for feature in [*words, *(f"{a} {b}" for a, b in pairwise(words))]:
            digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "big") % DIMENSIONS
            vector[bucket] += 1.0 if digest[4] & 1 else -1.0
        return _unit(vector)

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


def embedder(name: str | None = None) -> Embedder:
    """`local` (default) or `hash`, from the argument or `RAG_EMBEDDER`."""
    choice = name or os.environ.get("RAG_EMBEDDER") or "local"
    if choice == "local":
        return LocalModels()
    if choice == "hash":
        return HashEmbedder()
    raise ValueError(f"unknown embedder {choice!r}: use `local` or `hash`")
