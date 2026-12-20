"""What a corpus is made of: teams, people with a clearance level, documents with their rights."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

type Lang = Literal["fr", "en"]
type Status = Literal["current", "superseded"]

LANGS: tuple[Lang, ...] = ("fr", "en")
STATUSES: tuple[Status, ...] = ("current", "superseded")

LEVELS: dict[int, str] = {
    1: "internal",
    2: "team",
    3: "confidential",
    4: "executive",
}
"""Clearance levels. A document of level N is readable from clearance N up."""


@dataclass(frozen=True, slots=True)
class Team:
    """A group that documents are shared with. `staff` holds every employee."""

    id: str
    name: str


@dataclass(frozen=True, slots=True)
class User:
    """A person, their clearance level and the teams they belong to."""

    id: str
    name: str
    title: str
    office: str
    level: int
    teams: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Document:
    """A document and who may read it: any member of `teams` with clearance `level` or more.

    No team means nobody: a document is never readable by default.
    """

    id: str
    title: str
    department: str
    kind: str
    lang: Lang
    teams: tuple[str, ...]
    level: int
    effective: date
    body: str
    series: str | None = None
    version: int = 1
    status: Status = "current"
    tags: tuple[str, ...] = ()


def can_read(user: User, document: Document) -> bool:
    """The access rule, as the database applies it. Tests compare the two."""
    return user.level >= document.level and bool(set(user.teams) & set(document.teams))
