"""Split a Markdown document into passages that keep their context.

Sections (`## ` headings) are packed together up to `MAX_CHARS`; a longer section is cut between
paragraphs, so a table stays whole; a paragraph that alone is too long is cut between lines,
then between words. Every passage starts with the document title, which a passage alone would
lose, and stays within `MAX_CHARS`, below the embedding model's input limit.
"""

from __future__ import annotations

MAX_CHARS = 1200
MAX_TITLE = 200


def _split(text: str, limit: int) -> list[str]:
    """Cut `text` into pieces of at most `limit` characters: at line ends, then at spaces."""
    if len(text) <= limit:
        return [text]
    separator = "\n" if "\n" in text else " "
    pieces: list[str] = []
    current = ""
    for part in text.split(separator):
        if len(part) > limit:
            if current:
                pieces.append(current)
                current = ""
            if separator == "\n":
                pieces += _split(part, limit)
            else:
                pieces += [part[i : i + limit] for i in range(0, len(part), limit)]
        elif current and len(current) + len(separator) + len(part) > limit:
            pieces.append(current)
            current = part
        else:
            current = f"{current}{separator}{part}" if current else part
    if current:
        pieces.append(current)
    return pieces


def _blocks(body: str, limit: int) -> list[str]:
    """Sections, then paragraphs of sections that are too long."""
    sections: list[list[str]] = [[]]
    for line in body.splitlines():
        if line.startswith("# "):
            continue  # the title is added to every chunk
        if line.startswith("## ") and any(s.strip() for s in sections[-1]):
            sections.append([])
        sections[-1].append(line)
    blocks: list[str] = []
    for section in sections:
        text = "\n".join(section).strip()
        if not text:
            continue
        if len(text) <= limit:
            blocks.append(text)
        else:
            for paragraph in text.split("\n\n"):
                if paragraph.strip():
                    blocks += _split(paragraph.strip(), limit)
    return blocks


def chunk(title: str, body: str) -> list[str]:
    """The passages of a document, each prefixed with its title. Never empty."""
    title = title[:MAX_TITLE]
    budget = MAX_CHARS - len(title) - 2
    chunks: list[str] = []
    current = ""
    for block in _blocks(body, budget):
        if current and len(current) + 2 + len(block) > budget:
            chunks.append(current)
            current = block
        else:
            current = f"{current}\n\n{block}" if current else block
    if current or not chunks:
        chunks.append(current)
    return [f"{title}\n\n{c}".rstrip() for c in chunks]
