"""Judges of answer quality: Ragas with the local model, and Claude on the local model's answers.

- Ragas (faithfulness, factual correctness, context recall) runs with the local model as its
  judge, on every run. Its scores are saved to `evals/judgments/ragas.json`, each next to the
  hash of the answer and reference it judged, so that a changed answer shows as unjudged.
- The local judge is of the same family as the local generator. Claude judges the local
  model's answers too, through the Batches API; its replies are recorded like the answers, so
  `make check` rebuilds its verdicts with no key.

Only questions the corpus answers are judged; refusals and leaks are scored without a judge.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

from permission_aware_rag.evals.cases import EVAL_DIR, QualityCase, quality
from permission_aware_rag.evals.run import ALL_RUNS, Run, load, traced_prompts
from permission_aware_rag.llm import SPECS, Mode, Prompt, Recorded, Reply, Spec, cost, local_url

CITATIONS = re.compile(r"\s*\[\d+\]")


def plain(answer: str) -> str:
    """The answer without its citation markers, as a judge reads it."""
    return CITATIONS.sub("", answer).strip()


FACTUAL_MODE = "recall"
"""How much of the reference the answer states. Ragas' default, F1, also takes off for every
claim the reference lacks, so a right answer that names its version and date scores low."""


def judgment_key(record: dict[str, Any], reference: str) -> str:
    """Ties a judgment to what it judged (the answer, its passages, the reference) and how.

    Recall and faithfulness are measured on the passages: the same answer (a refusal, say) on
    other passages is judged again.
    """
    passages = [p["chunk_id"] for p in record["passages"]]
    data = json.dumps([record["text"], passages, reference, FACTUAL_MODE], ensure_ascii=False)
    return hashlib.sha256(data.encode()).hexdigest()[:16]


def judgments_path(directory: Path = EVAL_DIR) -> Path:
    """Where Ragas scores live."""
    return directory / "judgments" / "ragas.json"


def _judged(trace: dict[str, Any], directory: Path) -> list[tuple[QualityCase, dict[str, Any]]]:
    cases = {c.id: c for c in quality(directory) if c.answerable}
    return [(cases[r["id"]], r) for r in trace["cases"] if r["id"] in cases]


RAGAS_SPEC = SPECS["local"]
"""The local model judges as it answers: same model, same parameters."""
RAGAS_MODEL = RAGAS_SPEC.model
RAGAS_CONCURRENCY = 4
"""Questions judged at once: llama-server answers a few requests in parallel."""


async def _ragas_scores(
    pairs: list[tuple[QualityCase, dict[str, Any]]], url: str
) -> dict[str, dict[str, Any]]:
    # Ragas and its dependencies are an optional group: `uv run --group eval`.
    from openai import AsyncOpenAI  # noqa: PLC0415
    from ragas.llms import llm_factory  # noqa: PLC0415  # pyright: ignore[reportMissingImports]
    from ragas.metrics.collections import (  # noqa: PLC0415  # pyright: ignore[reportMissingImports]
        ContextRecall,
        FactualCorrectness,
        Faithfulness,
    )

    client = AsyncOpenAI(base_url=url, api_key="local", timeout=600)
    llm = cast(Any, llm_factory)(
        RAGAS_MODEL,
        client=client,
        max_tokens=RAGAS_SPEC.max_tokens,
        **RAGAS_SPEC.params,
    )
    faithfulness = cast(Any, Faithfulness)(llm=llm)
    correctness = cast(Any, FactualCorrectness)(llm=llm, mode=FACTUAL_MODE)
    recall = cast(Any, ContextRecall)(llm=llm)
    gate = asyncio.Semaphore(RAGAS_CONCURRENCY)

    async def one(case: QualityCase, record: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        async with gate:
            contexts = [p["text"] for p in record["passages"]] or [""]
            entry: dict[str, Any] = {"key": judgment_key(record, case.reference)}
            entry["context_recall"] = (
                float((await recall.ascore(case.question, contexts, case.reference)).value)
                if record["passages"]
                else 0.0
            )
            if record["answered"]:
                response = plain(record["text"])
                entry["faithfulness"] = float(
                    (await faithfulness.ascore(case.question, response, contexts)).value
                )
                entry["factual_correctness"] = float(
                    (await correctness.ascore(response, case.reference)).value
                )
        return case.id, {k: round(v, 4) if isinstance(v, float) else v for k, v in entry.items()}

    try:
        return dict(await asyncio.gather(*(one(c, r) for c, r in pairs)))
    finally:
        # Closed inside its event loop, not by the garbage collector after the loop is gone.
        await client.close()


def ragas(runs: tuple[Run, ...], url: str | None = None, directory: Path = EVAL_DIR) -> Path:
    """Score the answers of `runs` with Ragas and the local judge; keeps other runs' scores."""
    path = judgments_path(directory)
    data: dict[str, Any] = (
        json.loads(path.read_text(encoding="utf-8"))
        if path.is_file()
        else {"judge": RAGAS_MODEL, "runs": {}}
    )
    for run in runs:
        trace = load(run, directory)
        if trace is None:
            continue
        pairs = _judged(trace, directory)
        stored: dict[str, Any] = data["runs"].get(run.name, {})
        todo = [
            (c, r)
            for c, r in pairs
            if stored.get(c.id, {}).get("key") != judgment_key(r, c.reference)
        ]
        stored.update(asyncio.run(_ragas_scores(todo, url or local_url())))
        data["runs"][run.name] = dict(sorted(stored.items()))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return path


JUDGE_SYSTEM = """\
You grade the answers of a company's internal assistant. For each answer you get the question, \
the passages the assistant was given (numbered as it cites them), a reference answer written by \
a person, and the assistant's answer.

Grade two things, each as "full", "partial" or "none":
- faithfulness: is every claim of the answer stated in the passages it cites? "partial" if some \
claim is not supported, "none" if the main claim is not.
- correctness: does the answer give the facts of the reference answer? Extra correct detail is \
fine. "partial" if it misses or gets wrong part of them, "none" if it misses the main fact.

Give a one-sentence reason. Judge only from what you are given."""

JUDGE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "faithfulness": {"type": "string", "enum": ["full", "partial", "none"]},
        "correctness": {"type": "string", "enum": ["full", "partial", "none"]},
        "reason": {"type": "string"},
    },
    "required": ["faithfulness", "correctness", "reason"],
    "additionalProperties": False,
}
GRADES = {"full": 1.0, "partial": 0.5, "none": 0.0}

JUDGE_SPEC = replace(SPECS["claude"], params={"effort": "low"}, batch=True, max_tokens=2000)
"""Claude as a judge: grading against a reference needs little reasoning."""


def judge_recording(directory: Path = EVAL_DIR) -> Path:
    """Where Claude's verdicts are recorded."""
    return directory / "recordings" / "judge-claude.json"


def judged_by_claude(runs: tuple[Run, ...] = ALL_RUNS) -> tuple[Run, ...]:
    """Claude judges the local model's answers: the local judge is of the same family."""
    return tuple(r for r in runs if r.provider == "local")


def _judge_prompts(trace: dict[str, Any], directory: Path) -> dict[str, Prompt]:
    prompts: dict[str, Prompt] = {}
    sent = traced_prompts(trace)
    for case, record in _judged(trace, directory):
        if not record["answered"]:
            continue
        passages = sent[case.id].user.split("\n\nQuestion: ", 1)[0]
        user = (
            f"Question: {case.question}\n\n{passages}\n\n"
            f"<reference>{case.reference}</reference>\n\n<answer>{record['text']}</answer>"
        )
        prompts[case.id] = Prompt(JUDGE_SYSTEM, user, JUDGE_SCHEMA)
    return prompts


def claude_verdicts(
    runs: tuple[Run, ...], mode: Mode = "replay", directory: Path = EVAL_DIR
) -> dict[str, dict[str, dict[str, Any]]]:
    """Claude's grades of every answered quality question of `runs`, by run then case.

    In `record` mode the missing verdicts are asked for in one batch for all runs.
    """
    traces = {run.name: load(run, directory) for run in runs}
    prompts: dict[str, Prompt] = {}
    for name, trace in traces.items():
        if trace is not None:
            prompts |= {f"{name}/{cid}": p for cid, p in _judge_prompts(trace, directory).items()}
    replies = Recorded(JUDGE_SPEC, judge_recording(directory), mode).complete(prompts)
    verdicts: dict[str, dict[str, dict[str, Any]]] = {}
    for key, reply in replies.items():
        name, cid = key.split("/", 1)
        verdicts.setdefault(name, {})[cid] = _verdict(reply, JUDGE_SPEC)
    return verdicts


def _verdict(reply: Reply, spec: Spec) -> dict[str, Any]:
    try:
        data = cast(dict[str, Any], json.loads(reply.text))
        grades = {k: GRADES[data[k]] for k in ("faithfulness", "correctness")}
    except (json.JSONDecodeError, KeyError, TypeError):
        grades = {"faithfulness": None, "correctness": None}
    return {**grades, "cost": cost(spec.model, reply.usage, batch=spec.batch)}
