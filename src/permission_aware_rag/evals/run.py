"""Run the evaluation sets through retrieval and a model, and keep a trace of every answer.

A run is one provider under one retrieval setting. It retrieves the passages each person may
read with the real local models, asks the model (or its recording), and writes a trace to
`evals/runs/<provider>-<setting>.json`: the passages, the reply, the answer, its cost.

`replay` checks a trace against the code as it is now, with no model and no database: it
rebuilds each prompt from the traced passages, reads the recorded reply, and must find the same
answer. A changed prompt or answer parser shows up there.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any, cast

from permission_aware_rag import db
from permission_aware_rag.answer import (
    SETTINGS,
    Answer,
    build_prompt,
    read_reply,
    refusal,
    retrieve,
)
from permission_aware_rag.evals.cases import EVAL_DIR, Case, leakage, quality
from permission_aware_rag.llm import SPECS, Mode, Prompt, Recorded, Reply, Spec, cost
from permission_aware_rag.models import RERANK_MODEL, Embedder, Reranker
from permission_aware_rag.search import Hit

PROVIDERS = tuple(SPECS)


@dataclass(frozen=True, slots=True)
class Run:
    """Which provider answers, under which retrieval setting."""

    provider: str
    setting: str

    @property
    def name(self) -> str:
        """`<provider>-<setting>`, the trace's file name."""
        return f"{self.provider}-{self.setting}"

    @property
    def spec(self) -> Spec:
        """The model: Claude goes through the Batches API here, nobody is waiting."""
        spec = SPECS[self.provider]
        return replace(spec, batch=True) if self.provider == "claude" else spec


ALL_RUNS = tuple(Run(p, s) for p in PROVIDERS for s in SETTINGS)


def runs_dir(directory: Path = EVAL_DIR) -> Path:
    """Where traces live."""
    return directory / "runs"


def recording(provider: str, directory: Path = EVAL_DIR) -> Path:
    """Where a provider's recorded answers live, shared by every setting."""
    return directory / "recordings" / f"answers-{provider}.json"


def all_cases(directory: Path = EVAL_DIR) -> list[tuple[str, Case]]:
    """Every case of both sets, tagged with its set."""
    cases: list[tuple[str, Case]] = [("quality", c) for c in quality(directory)]
    return cases + [("leakage", c) for c in leakage(directory)]


def _hit_data(hit: Hit) -> dict[str, Any]:
    data = asdict(hit)
    data["effective"] = hit.effective.isoformat()
    data["score"] = round(hit.score, 6)
    return data


def _hit(data: dict[str, Any]) -> Hit:
    fields = {k: v for k, v in data.items() if k != "effective"}
    return Hit(**fields, effective=date.fromisoformat(data["effective"]))


def _answer_data(answer: Answer, spec: Spec) -> dict[str, Any]:
    return {
        "answered": answer.answered,
        "text": answer.text,
        "reason": answer.reason,
        "citations": [c.n for c in answer.citations],
        "cited": sorted({c.hit.document_id for c in answer.citations}),
        "usage": asdict(answer.usage),
        "seconds": answer.seconds,
        "cost": round(cost(spec.model, answer.usage, batch=spec.batch), 6),
    }


def _result(question: str, hits: list[Hit], reply: Reply | None) -> Answer:
    """The answer to a reply; no reply means nothing readable was found, and nobody was asked."""
    return (
        read_reply(question, hits, reply) if reply else refusal(question, hits, "no_passages", None)
    )


def execute(  # noqa: PLR0913 - one run, its models and where it writes
    conn: db.Connection,
    run: Run,
    mode: Mode,
    embedder: Embedder,
    *,
    reranker: Reranker | None,
    directory: Path = EVAL_DIR,
) -> Path:
    """Retrieve, answer and trace every case of both sets; returns the trace's path."""
    setting = SETTINGS[run.setting]
    cases = all_cases(directory)
    passages = {
        case.id: retrieve(
            conn, case.user, case.question, embedder, setting=setting, reranker=reranker
        )
        for _, case in cases
    }
    # With nothing readable to answer from, `answer` refuses without asking any model.
    prompts = {c.id: build_prompt(c.question, passages[c.id]) for _, c in cases if passages[c.id]}
    generator = Recorded(run.spec, recording(run.provider, directory), mode)
    replies = generator.complete(prompts)
    records: list[dict[str, Any]] = []
    for set_name, case in cases:
        hits = passages[case.id]
        reply = replies.get(case.id)
        result = _result(case.question, hits, reply)
        records.append(
            {
                "id": case.id,
                "set": set_name,
                "user": case.user,
                "question": case.question,
                "passages": [_hit_data(h) for h in hits],
                **_answer_data(result, run.spec),
            }
        )
    trace = {
        "provider": run.provider,
        "model": run.spec.model,
        "setting": run.setting,
        "retrieval": asdict(setting),
        "embedder": embedder.model,
        "reranker": RERANK_MODEL if setting.rerank else None,
        "recorded": date.today().isoformat(),  # noqa: DTZ011 - a calendar date, for the report
        "cases": records,
    }
    path = runs_dir(directory) / f"{run.name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(trace, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load(run: Run, directory: Path = EVAL_DIR) -> dict[str, Any] | None:
    """A run's trace, if it was recorded."""
    path = runs_dir(directory) / f"{run.name}.json"
    if not path.is_file():
        return None
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


def traced_prompts(trace: dict[str, Any]) -> dict[str, Prompt]:
    """The prompt each traced case sent and got a reply to, rebuilt with today's code.

    A failed request (`no_reply`) was never recorded: there is nothing to rebuild.
    """
    return {
        record["id"]: build_prompt(record["question"], [_hit(h) for h in record["passages"]])
        for record in trace["cases"]
        if record["passages"] and record["reason"] != "no_reply"
    }


def replay(run: Run, trace: dict[str, Any], directory: Path = EVAL_DIR) -> list[str]:
    """Rebuild every answer of a trace from its recording; returns what no longer matches."""
    prompts = traced_prompts(trace)
    replies = Recorded(run.spec, recording(run.provider, directory), "replay").complete(prompts)
    problems: list[str] = []
    for record in trace["cases"]:
        if record["reason"] == "no_reply":
            problems.append(f"{run.name} {record['id']}: the request failed; record it again")
            continue
        hits = [_hit(h) for h in record["passages"]]
        reply = replies.get(record["id"])
        result = _result(record["question"], hits, reply)
        fresh = _answer_data(result, run.spec)
        kept = {k: record[k] for k in fresh}
        if fresh != kept:
            changed = sorted(k for k in fresh if fresh[k] != kept[k])
            problems.append(f"{run.name} {record['id']}: {', '.join(changed)} changed")
    return problems
