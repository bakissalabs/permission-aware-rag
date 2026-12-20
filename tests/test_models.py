from __future__ import annotations

import json
import math
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from permission_aware_rag.db import DIMENSIONS
from permission_aware_rag.models import (
    QUERY_INSTRUCTION,
    HashEmbedder,
    LocalModels,
    ModelServerError,
    model_url,
)


def test_hash_embedder_is_deterministic_and_unit() -> None:
    embedder = HashEmbedder()
    a, b = embedder.embed_documents(["congés payés", "congés payés"])
    assert a == b
    assert len(a) == DIMENSIONS
    assert math.isclose(sum(v * v for v in a), 1.0)


class FakeServer(BaseHTTPRequestHandler):
    """Answers like llama-server, records what it was asked."""

    requests: list[dict[str, Any]] = []  # noqa: RUF012 - shared on purpose, reset per test
    dimensions = DIMENSIONS

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeServer.requests.append({"path": self.path, **body})
        if self.path.endswith("/embeddings"):
            data = [
                {"index": i, "embedding": [float(i + 1)] * self.dimensions}
                for i in reversed(range(len(body["input"])))
            ]
            answer: dict[str, Any] = {"data": data}
        else:
            answer = {"results": [{"index": i, "relevance_score": 1.0 / (i + 1)}
                                  for i in range(len(body["documents"]))]}  # fmt: skip
        payload = json.dumps(answer).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        pass


@pytest.fixture
def fake_url() -> Iterator[str]:
    FakeServer.requests = []
    FakeServer.dimensions = DIMENSIONS
    server = HTTPServer(("127.0.0.1", 0), FakeServer)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()
    server.server_close()


def test_local_models_batch_order_and_query_instruction(fake_url: str) -> None:
    models = LocalModels(fake_url, batch=2)
    vectors = models.embed_documents(["a", "b", "c"])
    assert [len(r["input"]) for r in FakeServer.requests] == [2, 1]
    # The server answers out of order; vectors come back in input order, normalized.
    assert vectors[0] == vectors[1] == vectors[2]
    assert math.isclose(sum(v * v for v in vectors[0]), 1.0)
    models.embed_query("congés")
    assert FakeServer.requests[-1]["input"] == [QUERY_INSTRUCTION + "congés"]
    assert models.rerank("q", ["x", "y"]) == [1.0, 0.5]


def test_local_models_refuse_wrong_dimensions(fake_url: str) -> None:
    FakeServer.dimensions = 768
    with pytest.raises(ModelServerError, match="expected 1024"):
        LocalModels(fake_url).embed_documents(["a"])


def test_local_models_down() -> None:
    with pytest.raises(ModelServerError, match="hash embedder"):
        LocalModels("http://127.0.0.1:9/v1", timeout=2).embed_documents(["a"])


@pytest.mark.local_ai
def test_real_local_model_ranks_the_french_policy_for_an_english_question() -> None:
    models = LocalModels(timeout=5)
    try:
        models.embed_documents(["ping"])
    except ModelServerError:
        pytest.skip(f"no model server at {model_url()}")
    passages = [
        "Politique de congés payés : 27 jours ouvrés par an, plus 8 jours de RTT.",
        "Runbook: restart the billing service with kubectl rollout restart.",
    ]
    query = models.embed_query("How many days of paid leave do I get?")
    scores = [sum(q * p for q, p in zip(query, vector, strict=True))
              for vector in models.embed_documents(passages)]  # fmt: skip
    assert scores[0] > scores[1]
    reranked = models.rerank("How many days of paid leave do I get?", passages)
    assert reranked[0] > reranked[1]
