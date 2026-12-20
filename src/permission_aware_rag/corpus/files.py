"""Write a corpus to disk and read it back.

Layout: `directory.json` (teams and people), `index.json` (one entry per document, with its
rights), `documents/<id>.md` (the text), `manifest.json` (version, seed, SHA-256 of each file).
Files are byte-stable: sorted keys, fixed indentation, `\\n` line ends, no timestamps.

The ingestion reads the same files, so editing them by hand (a right removed in `index.json`, a
paragraph changed in a document) is how a change in the source system is simulated.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, cast

from permission_aware_rag.corpus.generator import Corpus
from permission_aware_rag.corpus.model import (
    LANGS,
    LEVELS,
    STATUSES,
    Document,
    Lang,
    Status,
    Team,
    User,
)

DEFAULT_DIR = Path("data/corpus")
"""Where the published corpus lives, from the repository's root."""
DIRECTORY = "directory.json"
INDEX = "index.json"
MANIFEST = "manifest.json"
DOCUMENTS = "documents"
DOCUMENT_ID = re.compile(r"[a-z0-9][a-z0-9.-]*")


def _json(data: Any) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def document_path(document_id: str) -> str:
    """Where a document's text lives, relative to the corpus directory."""
    return f"{DOCUMENTS}/{document_id}.md"


def render(corpus: Corpus) -> dict[str, bytes]:
    """Every file of the corpus by relative path, manifest included."""
    files: dict[str, bytes] = {
        DIRECTORY: _json(
            {
                "version": corpus.version,
                "seed": corpus.seed,
                "levels": {str(k): v for k, v in LEVELS.items()},
                "teams": [{"id": t.id, "name": t.name} for t in corpus.teams],
                "users": [
                    {
                        "id": u.id,
                        "name": u.name,
                        "title": u.title,
                        "office": u.office,
                        "level": u.level,
                        "teams": sorted(u.teams),
                    }
                    for u in corpus.users
                ],
            }
        ),
        INDEX: _json(
            {
                "version": corpus.version,
                "seed": corpus.seed,
                "documents": [
                    {
                        "id": d.id,
                        "title": d.title,
                        "department": d.department,
                        "kind": d.kind,
                        "lang": d.lang,
                        "teams": sorted(d.teams),
                        "level": d.level,
                        "effective": d.effective.isoformat(),
                        "series": d.series,
                        "version": d.version,
                        "status": d.status,
                        "tags": list(d.tags),
                        "path": document_path(d.id),
                    }
                    for d in corpus.documents
                ],
            }
        ),
    }
    for d in corpus.documents:
        files[document_path(d.id)] = d.body.encode()
    files[MANIFEST] = _json(
        {
            "generator": "permission-aware-rag",
            "version": corpus.version,
            "seed": corpus.seed,
            "documents": len(corpus.documents),
            "users": len(corpus.users),
            "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
        }
    )
    return files


def digest(files: dict[str, bytes]) -> str:
    """One hash for a whole corpus: the hash of its manifest."""
    return hashlib.sha256(files[MANIFEST]).hexdigest()


def write(corpus: Corpus, directory: Path) -> dict[str, bytes]:
    """Write every file of the corpus into `directory`, removing documents no longer in it."""
    files = render(corpus)
    (directory / DOCUMENTS).mkdir(parents=True, exist_ok=True)
    for stale in (directory / DOCUMENTS).glob("*.md"):
        if f"{DOCUMENTS}/{stale.name}" not in files:
            stale.unlink()
    for name, data in files.items():
        (directory / name).write_bytes(data)
    return files


def stale_files(directory: Path, expected: dict[str, bytes]) -> list[str]:
    """Files that differ from `expected`, are missing, or should not be there."""
    stale = [
        name
        for name, data in expected.items()
        if not (directory / name).is_file() or (directory / name).read_bytes() != data
    ]
    stale += sorted(
        f"{DOCUMENTS}/{p.name}"
        for p in (directory / DOCUMENTS).glob("*")
        if f"{DOCUMENTS}/{p.name}" not in expected
    )
    return stale


# Reading ------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Source:
    """What the ingestion reads: the directory and every document with its rights."""

    teams: tuple[Team, ...]
    users: tuple[User, ...]
    documents: tuple[Document, ...]


def _lang(value: str) -> Lang:
    if value not in LANGS:
        raise ValueError(f"unknown language {value!r}")
    return value


def _status(value: str) -> Status:
    if value not in STATUSES:
        raise ValueError(f"unknown status {value!r}")
    return value


def _level(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value not in LEVELS:
        raise ValueError(f"unknown level {value!r}")
    return value


def read(directory: Path) -> Source:
    """Read and check a corpus directory. Unknown teams or levels are refused, not ignored."""
    people = json.loads((directory / DIRECTORY).read_text(encoding="utf-8"))
    teams = tuple(Team(t["id"], t["name"]) for t in people["teams"])
    known = {t.id for t in teams}
    users: list[User] = []
    for u in people["users"]:
        unknown = set(u["teams"]) - known
        if unknown:
            raise ValueError(f"user {u['id']}: unknown teams {sorted(unknown)}")
        users.append(
            User(u["id"], u["name"], u["title"], u["office"], _level(u["level"]), tuple(u["teams"]))
        )
    index = json.loads((directory / INDEX).read_text(encoding="utf-8"))
    documents: list[Document] = []
    for d in cast(list[dict[str, Any]], index["documents"]):
        if not DOCUMENT_ID.fullmatch(d["id"]):
            raise ValueError(f"bad document id {d['id']!r}")
        unknown = set(d["teams"]) - known
        if unknown:
            raise ValueError(f"document {d['id']}: unknown teams {sorted(unknown)}")
        documents.append(
            Document(
                id=d["id"],
                title=d["title"],
                department=d["department"],
                kind=d["kind"],
                lang=_lang(d["lang"]),
                teams=tuple(d["teams"]),
                level=_level(d["level"]),
                effective=date.fromisoformat(d["effective"]),
                body=(directory / document_path(d["id"])).read_text(encoding="utf-8"),
                series=d["series"],
                version=d["version"],
                status=_status(d["status"]),
                tags=tuple(d["tags"]),
            )
        )
    ids = [d.id for d in documents]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate document ids in the index")
    return Source(teams, tuple(users), tuple(documents))


PUBLISHED: dict[str, str] = {
    "1.0.0": "8d1dd4fffa9466f1e1c32a9d649900fcbdce77eb2ca221469cb192eebf5d97f7",
    "1.1.0": "a8f9e0997725e64bff0be928b88719988b7e29e058ff56fc6a3ea7cd84e58679",
}
"""Digest of the corpus each released generator version gives with the default seed."""
