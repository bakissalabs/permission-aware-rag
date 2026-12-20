"""The staff directory of Norvane, a made-up fleet telematics company in Lyon and Lisbon."""

from __future__ import annotations

import random
import unicodedata

from permission_aware_rag.corpus.model import Team, User

COMPANY = "Norvane"

TEAMS: tuple[Team, ...] = (
    Team("staff", "All staff"),
    Team("direction", "Executive committee"),
    Team("hr", "People"),
    Team("finance", "Finance"),
    Team("sales", "Sales"),
    Team("engineering", "Engineering"),
    Team("security", "Security"),
)

# Fixed people, referenced by tests and demos. Everyone else is drawn from the seed.
CEO = "helene.marchand"
HR_MANAGER = "alice.morel"
SALES_REP = "bruno.leroy"
ENGINEER = "joana.silva"
INTERN = "emma.petit"
CONTRACTOR = "sam.okafor"

PERSONAS: tuple[User, ...] = (
    User(CEO, "Hélène Marchand", "Chief Executive Officer", "Lyon", 4, ("direction", "staff")),
    User("marc.dubois", "Marc Dubois", "Chief Financial Officer", "Lyon", 4,
         ("direction", "finance", "staff")),
    User("rui.almeida", "Rui Almeida", "Chief Technology Officer", "Lisbon", 4,
         ("direction", "engineering", "staff")),
    User("claire.fontaine", "Claire Fontaine", "Chief People Officer", "Lyon", 4,
         ("direction", "hr", "staff")),
    User("thomas.girard", "Thomas Girard", "Chief Revenue Officer", "Lyon", 4,
         ("direction", "sales", "staff")),
    User(HR_MANAGER, "Alice Morel", "HR Manager", "Lyon", 3, ("hr", "staff")),
    User(SALES_REP, "Bruno Leroy", "Account Executive", "Lyon", 2, ("sales", "staff")),
    User(ENGINEER, "Joana Silva", "Senior Backend Engineer", "Lisbon", 2, ("engineering", "staff")),
    User(INTERN, "Emma Petit", "Sales Intern", "Lyon", 1, ("sales", "staff")),
    # An outside contractor with an account and no team: they must see nothing at all.
    User(CONTRACTOR, "Sam Okafor", "External Contractor", "Lisbon", 1, ()),
)  # fmt: skip

FIRST_FR = (
    "Julien", "Camille", "Nicolas", "Sophie", "Antoine", "Laura", "Mathieu", "Pauline",
    "Romain", "Chloé", "Pierre", "Manon", "Vincent", "Léa", "Guillaume", "Sarah", "Hugo",
    "Inès", "Maxime", "Juliette", "Florian", "Margaux", "Adrien", "Lucie", "Benoît", "Anaïs",
    "Yann", "Nadia", "Karim", "Elodie",
)  # fmt: skip
LAST_FR = (
    "Martin", "Bernard", "Durand", "Lefebvre", "Moreau", "Laurent", "Simon", "Michel",
    "Garcia", "David", "Bertrand", "Roux", "Vincent", "Fournier", "Rousseau", "Blanc",
    "Guerin", "Muller", "Henry", "Roussel", "Nicolas", "Perrin", "Morin", "Mathieu",
    "Clement", "Gauthier", "Dumont", "Lopez", "Mercier", "Benali",
)  # fmt: skip
FIRST_PT = (
    "João", "Inês", "Tiago", "Beatriz", "Miguel", "Carolina", "Pedro", "Mariana", "André",
    "Rita", "Diogo", "Sofia", "Nuno", "Catarina", "Ricardo", "Daniel", "Ana", "Bruno",
)  # fmt: skip
LAST_PT = (
    "Santos", "Ferreira", "Pereira", "Oliveira", "Costa", "Rodrigues", "Martins", "Jesus",
    "Sousa", "Fernandes", "Gonçalves", "Gomes", "Lopes", "Marques", "Alves", "Ribeiro",
)  # fmt: skip

# Department, office, headcount drawn on top of the fixed people.
STAFFING: tuple[tuple[str, str, int], ...] = (
    ("sales", "Lyon", 14),
    ("engineering", "Lyon", 12),
    ("engineering", "Lisbon", 14),
    ("hr", "Lyon", 3),
    ("finance", "Lyon", 4),
    ("security", "Lisbon", 4),
)

TITLES: dict[str, tuple[str, str, str]] = {
    "sales": ("Sales Development Representative", "Account Executive", "Sales Manager"),
    "engineering": ("Software Engineer", "Senior Software Engineer", "Engineering Manager"),
    "hr": ("HR Assistant", "HR Business Partner", "Head of Talent"),
    "finance": ("Accountant", "Financial Controller", "Head of Accounting"),
    "security": ("Security Analyst", "Security Engineer", "Head of Security"),
}


def ascii_id(first: str, last: str) -> str:
    """`first.last` without accents, as the identity provider spells it."""
    raw = f"{first}.{last}".lower().replace(" ", "")
    return unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode()


def draw_people(rng: random.Random) -> tuple[User, ...]:
    """The whole directory: the fixed people first, then everyone drawn from the seed."""
    people = list(PERSONAS)
    taken = {p.id for p in people}
    for department, office, count in STAFFING:
        firsts, lasts = (FIRST_FR, LAST_FR) if office == "Lyon" else (FIRST_PT, LAST_PT)
        for n in range(count):
            while True:
                first, last = rng.choice(firsts), rng.choice(lasts)
                user_id = ascii_id(first, last)
                if user_id not in taken:
                    taken.add(user_id)
                    break
            # One manager per department and office, then a mix of seniors and juniors.
            level = 3 if n == 0 else rng.choice((1, 2, 2))
            people.append(
                User(
                    user_id, f"{first} {last}", TITLES[department][level - 1], office, level,
                    (department, "staff"),
                )
            )  # fmt: skip
    return tuple(people)
