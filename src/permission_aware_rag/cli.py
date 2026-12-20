"""Command line: `rag generate | verify | ingest | search | ask | token | eval`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from permission_aware_rag import auth
from permission_aware_rag.answer import SETTINGS
from permission_aware_rag.corpus import files
from permission_aware_rag.corpus.generator import DEFAULT_SEED, GENERATOR_VERSION, generate
from permission_aware_rag.llm import SPECS

CORPUS_DIR = files.DEFAULT_DIR
EVAL_DIR = Path("evals")


def _generate(args: argparse.Namespace) -> int:
    written = files.write(generate(args.seed), args.out)
    print(f"corpus {GENERATOR_VERSION}, seed {args.seed}: {files.digest(written)}")
    return 0


def _verify(args: argparse.Namespace) -> int:
    """Regenerate from the manifest's seed and compare byte for byte."""
    manifest = json.loads((args.dir / files.MANIFEST).read_text(encoding="utf-8"))
    if manifest["version"] != GENERATOR_VERSION:
        print(f"{args.dir} holds {manifest['version']}, generator is {GENERATOR_VERSION}")
        return 1
    expected = files.render(generate(manifest["seed"]))
    stale = files.stale_files(args.dir, expected)
    if stale:
        shown = ", ".join(stale[:5]) + (f" and {len(stale) - 5} more" if len(stale) > 5 else "")
        print(f"out of date: {shown}; run `make corpus`")
        return 1
    published = files.PUBLISHED.get(GENERATOR_VERSION)
    if manifest["seed"] == DEFAULT_SEED and published != files.digest(expected):
        print(f"output of {GENERATOR_VERSION} changed: bump GENERATOR_VERSION and PUBLISHED")
        return 1
    print(f"corpus {GENERATOR_VERSION} regenerates identically: {files.digest(expected)}")
    return 0


def _ingest(args: argparse.Namespace) -> int:
    from permission_aware_rag import db  # noqa: PLC0415
    from permission_aware_rag.ingest import ingest  # noqa: PLC0415
    from permission_aware_rag.models import embedder  # noqa: PLC0415

    source = files.read(args.corpus)
    with db.connect() as conn:
        db.migrate(conn)
        report = ingest(conn, source, embedder(args.embedder))
    print(report.summary())
    return 0


def _search(args: argparse.Namespace) -> int:
    from permission_aware_rag import db  # noqa: PLC0415
    from permission_aware_rag.models import LocalModels, embedder  # noqa: PLC0415
    from permission_aware_rag.search import search  # noqa: PLC0415

    with db.connect() as conn:
        hits = search(
            conn, args.user, args.query, embedder(args.embedder), k=args.k,
            reranker=LocalModels() if args.rerank else None,
        )  # fmt: skip
    if not hits:
        print(f"nothing {args.user} may read matches")
    for hit in hits:
        status = "" if hit.status == "current" else f" [{hit.status}]"
        print(f"{hit.score:.4f}  {hit.document_id}{status}  {hit.title}")
    return 0


def _ask(args: argparse.Namespace) -> int:
    from permission_aware_rag import db  # noqa: PLC0415
    from permission_aware_rag.answer import answer  # noqa: PLC0415
    from permission_aware_rag.llm import live, load_env_file  # noqa: PLC0415
    from permission_aware_rag.models import LocalModels, embedder  # noqa: PLC0415

    if args.env_file:
        load_env_file(args.env_file)
    with db.connect(db.api_database_url()) as conn:
        result = answer(
            conn, args.user, args.question, embedder(args.embedder), live(SPECS[args.provider]),
            setting=SETTINGS[args.setting], reranker=LocalModels(),
        )  # fmt: skip
    print(result.text)
    for citation in result.citations:
        hit = citation.hit
        print(f"  [{citation.n}] {hit.document_id} v{hit.version} ({hit.status}) {hit.title}")
    return 0


def _token(args: argparse.Namespace) -> int:

    print(auth.issue(args.user, auth.secret(), ttl=args.ttl))
    return 0


def _eval_run(args: argparse.Namespace) -> int:
    from permission_aware_rag import db  # noqa: PLC0415
    from permission_aware_rag.evals.run import PROVIDERS, Run, execute  # noqa: PLC0415
    from permission_aware_rag.llm import load_env_file  # noqa: PLC0415
    from permission_aware_rag.models import LocalModels  # noqa: PLC0415

    if args.env_file:
        load_env_file(args.env_file)
    models = LocalModels()
    with db.connect(db.api_database_url()) as conn:
        for provider in args.provider or PROVIDERS:
            for setting in args.setting or SETTINGS:
                path = execute(
                    conn,
                    Run(provider, setting),
                    args.mode,
                    models,
                    reranker=models,
                    directory=args.dir,
                )
                print(f"traced {path}")
    return 0


def _eval_judge(args: argparse.Namespace) -> int:
    from permission_aware_rag.evals import judge  # noqa: PLC0415
    from permission_aware_rag.evals.run import ALL_RUNS  # noqa: PLC0415
    from permission_aware_rag.llm import load_env_file  # noqa: PLC0415

    if args.env_file:
        load_env_file(args.env_file)
    runs = tuple(r for r in ALL_RUNS if not args.run or r.name in args.run)
    if args.judge == "ragas":
        print(f"scored {judge.ragas(runs, directory=args.dir)}")
    else:
        verdicts = judge.claude_verdicts(judge.judged_by_claude(runs), args.mode, args.dir)
        print(f"judged {sum(len(v) for v in verdicts.values())} answers")
    return 0


def _eval_report(args: argparse.Namespace) -> int:
    from permission_aware_rag.evals import report  # noqa: PLC0415

    return report.write(args.dir, check=args.check)


def main(argv: list[str] | None = None) -> int:  # noqa: PLR0915 - one line per option
    """Entry point."""
    parser = argparse.ArgumentParser(prog="rag", description=__doc__)
    commands = parser.add_subparsers(required=True)

    sub = commands.add_parser("generate", help="write the synthetic corpus")
    sub.add_argument("--seed", type=int, default=DEFAULT_SEED)
    sub.add_argument("--out", type=Path, default=CORPUS_DIR)
    sub.set_defaults(func=_generate)

    sub = commands.add_parser("verify", help="check the corpus regenerates identically")
    sub.add_argument("--dir", type=Path, default=CORPUS_DIR)
    sub.set_defaults(func=_verify)

    sub = commands.add_parser("ingest", help="index what changed in the corpus")
    sub.add_argument("--corpus", type=Path, default=CORPUS_DIR)
    sub.add_argument("--embedder", choices=("local", "hash"))
    sub.set_defaults(func=_ingest)

    sub = commands.add_parser("search", help="search as one person")
    sub.add_argument("--user", required=True, help="directory id, e.g. bruno.leroy")
    sub.add_argument("-k", type=int, default=8)
    sub.add_argument("--embedder", choices=("local", "hash"))
    sub.add_argument("--rerank", action="store_true", help="rescore with the local reranker")
    sub.add_argument("query")
    sub.set_defaults(func=_search)

    sub = commands.add_parser("ask", help="answer a question as one person, with citations")
    sub.add_argument("--user", required=True, help="directory id, e.g. bruno.leroy")
    sub.add_argument("--provider", choices=tuple(SPECS), default="local")
    sub.add_argument("--setting", choices=tuple(SETTINGS), default="hybrid")
    sub.add_argument("--embedder", choices=("local", "hash"))
    sub.add_argument("--env-file", type=Path, help="read ANTHROPIC_API_KEY from this file")
    sub.add_argument("question")
    sub.set_defaults(func=_ask)

    sub = commands.add_parser("token", help="sign a bearer token for the API")
    sub.add_argument("user", help="directory id, e.g. bruno.leroy")
    sub.add_argument("--ttl", type=int, default=auth.DEFAULT_TTL, help="seconds")
    sub.set_defaults(func=_token)

    where = argparse.ArgumentParser(add_help=False)
    where.add_argument("--dir", type=Path, default=EVAL_DIR, help="evaluation set (evals/hard)")
    evals = commands.add_parser("eval", help="quality and leakage evaluations").add_subparsers(
        required=True
    )
    sub = evals.add_parser("run", parents=[where], help="answer both sets and trace every answer")
    sub.add_argument("--provider", action="append", choices=tuple(SPECS))
    sub.add_argument("--setting", action="append", choices=tuple(SETTINGS))
    sub.add_argument(
        "--mode", choices=("replay", "record"), default="replay",
        help="record: call the model for prompts not yet recorded (Claude is billed)",
    )  # fmt: skip
    sub.add_argument("--env-file", type=Path, help="read ANTHROPIC_API_KEY from this file")
    sub.set_defaults(func=_eval_run)

    sub = evals.add_parser("judge", parents=[where], help="score traced answers")
    sub.add_argument("--judge", choices=("ragas", "claude"), required=True)
    sub.add_argument("--run", action="append", help="e.g. local-hybrid; all by default")
    sub.add_argument("--mode", choices=("replay", "record"), default="replay")
    sub.add_argument("--env-file", type=Path, help="read ANTHROPIC_API_KEY from this file")
    sub.set_defaults(func=_eval_judge)

    sub = evals.add_parser("report", parents=[where], help="write REPORT.md from the traces")
    sub.add_argument("--check", action="store_true", help="fail on a leak or a stale report")
    sub.set_defaults(func=_eval_report)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
