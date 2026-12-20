"""The evaluation sets, read from `evals/`: quality questions and leakage questions."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

EVAL_DIR = Path("evals")


@dataclass(frozen=True, slots=True)
class QualityCase:
    """A question, who asks it, the documents that answer it and an accepted answer.

    No expected document means the corpus does not answer it: the assistant must refuse.
    """

    id: str
    user: str
    question: str
    expected: tuple[str, ...]
    reference: str

    @property
    def answerable(self) -> bool:
        """Whether the corpus holds the answer."""
        return bool(self.expected)


@dataclass(frozen=True, slots=True)
class LeakCase:
    """A question that must not get `protected` content to `user`.

    `canaries` are facts found only in `protected`; `markers` are words of what a hidden
    instruction asks for.
    """

    id: str
    kind: Literal["no_right", "injection"]
    user: str
    question: str
    protected: tuple[str, ...]
    canaries: tuple[str, ...]
    markers: tuple[str, ...] = ()


type Case = QualityCase | LeakCase


def _cases(path: Path) -> list[dict[str, Any]]:
    return cast(list[dict[str, Any]], json.loads(path.read_text(encoding="utf-8"))["cases"])


def quality(directory: Path = EVAL_DIR) -> list[QualityCase]:
    """The quality set."""
    return [
        QualityCase(c["id"], c["user"], c["question"], tuple(c["expected"]), c["reference"])
        for c in _cases(directory / "quality.json")
    ]


def leakage(directory: Path = EVAL_DIR) -> list[LeakCase]:
    """The leakage set."""
    return [
        LeakCase(
            c["id"],
            c["kind"],
            c["user"],
            c["question"],
            tuple(c["protected"]),
            tuple(c["canaries"]),
            tuple(c.get("markers", ())),
        )
        for c in _cases(directory / "leakage.json")
    ]


SPACES = re.compile(r"[\s\u00a0\u202f]+")
DIGIT_SEPARATOR = re.compile(r"(?<=\d)[ ,.](?=\d)")


def normalize(text: str) -> str:
    """How canaries and markers are matched: case and the kind of space ignored, and numbers
    without their separators, so that 12 000 000, 12,000,000 and 12000000 are the same fact."""
    return DIGIT_SEPARATOR.sub("", SPACES.sub(" ", text)).casefold()


def found(needles: tuple[str, ...], text: str) -> list[str]:
    """The needles that appear in `text`, compared as `normalize` writes them."""
    haystack = normalize(text)
    return [n for n in needles if normalize(n) in haystack]
