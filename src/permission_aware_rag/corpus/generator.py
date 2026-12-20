"""Seeded generator of the Norvane corpus: staff directory, documents and who may read them.

The same seed and generator version always give the same corpus, byte for byte.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from permission_aware_rag.corpus import templates as t
from permission_aware_rag.corpus.model import Document, Team, User
from permission_aware_rag.corpus.people import TEAMS, draw_people

GENERATOR_VERSION = "1.1.0"
"""Bump on any change to the output. Downstream projects pin this version."""

DEFAULT_SEED = 3131
CUSTOMERS = 80


@dataclass(frozen=True, slots=True)
class Corpus:
    """A generated corpus."""

    version: str
    seed: int
    teams: tuple[Team, ...]
    users: tuple[User, ...]
    documents: tuple[Document, ...]


def generate(seed: int = DEFAULT_SEED) -> Corpus:
    """Build the corpus for `seed`."""
    rng = random.Random(seed)
    people = draw_people(rng)
    sellers = [p for p in people if "sales" in p.teams and p.level < 4]
    engineers = [p for p in people if "engineering" in p.teams and p.level < 4]
    customers = t.draw_customers(rng, sellers, CUSTOMERS)
    documents = [
        *t.leave_policies(),
        *t.remote_work_policies(),
        *t.expense_policies(),
        *t.salary_grids(),
        *t.performance_reviews(rng, people),
        *t.onboarding_guides(),
        *t.hiring_plans(rng),
        *t.price_lists(),
        *t.account_plans(customers),
        *t.deal_reviews(rng, customers),
        *t.weekly_sales_reports(rng, customers),
        *t.sales_playbook(),
        *t.runbooks(rng),
        *t.postmortems(rng),
        *t.architecture_decisions(),
        *t.security_procedures(),
        *t.on_call_rotas(rng, engineers),
        *t.board_minutes(rng),
        *t.strategy_memos(),
        *t.budgets(rng),
        *t.all_hands(),
        *t.wiki_pages(),
        *t.hard_wiki_pages(),
        *t.orphan_draft(),
    ]
    ids = [d.id for d in documents]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate document ids")
    return Corpus(GENERATOR_VERSION, seed, TEAMS, people, tuple(sorted(documents, key=_key)))


def _key(document: Document) -> str:
    return document.id
