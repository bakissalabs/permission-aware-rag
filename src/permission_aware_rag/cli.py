"""Command line: `rag generate | verify | ingest | search`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from permission_aware_rag.corpus import files
from permission_aware_rag.corpus.generator import DEFAULT_SEED, GENERATOR_VERSION, generate

CORPUS_DIR = Path("data/corpus")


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
    # The database and model imports are deferred: `generate` and `verify` need neither.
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


def main(argv: list[str] | None = None) -> int:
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

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
