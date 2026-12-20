from __future__ import annotations

from permission_aware_rag.chunking import MAX_CHARS, chunk


def test_short_document_is_one_chunk_with_its_title() -> None:
    assert chunk("Guide", "# Guide\n\n## Day one\n\nHello.\n") == ["Guide\n\n## Day one\n\nHello."]


def test_empty_body_still_gives_one_chunk() -> None:
    assert chunk("Empty", "") == ["Empty"]


def test_long_document_is_split_between_sections_and_tables_stay_whole() -> None:
    table = "\n".join(["| a | b |", "|---|---|", *(f"| row {n} | {n} |" for n in range(30))])
    sections = [f"## Section {n}\n\n" + ("word " * 120).strip() for n in range(6)]
    body = "# Title\n\n" + "\n\n".join([*sections[:3], f"## Table\n\n{table}", *sections[3:]])
    chunks = chunk("Title", body)
    assert len(chunks) > 1
    assert all(c.startswith("Title\n\n") for c in chunks)
    assert all(len(c) <= MAX_CHARS for c in chunks)
    assert sum(table in c for c in chunks) == 1
    assert sum(c.count("## Section") for c in chunks) == 6


def test_oversize_paragraph_and_title_stay_within_the_limit() -> None:
    lines = "\n".join("line " + "x" * 90 for _ in range(40))
    words = " ".join(["mot"] * 900)
    blob = "z" * 3000
    chunks = chunk("T" * 5000, f"## A\n\n{lines}\n\n{words}\n\n{blob}")
    assert all(len(c) <= MAX_CHARS for c in chunks)
    joined = "".join(chunks)
    assert joined.count("line ") == 40
    assert joined.count("mot") == 900
    assert joined.count("z") == 3000
