"""Hybrid retrieval: the keyword ranking takes part for questions written as sentences."""

from __future__ import annotations

from permission_aware_rag import db
from permission_aware_rag.models import HashEmbedder
from permission_aware_rag.search import search

CEO = "helene.marchand"
QUESTION = "Quel est le prix du module Route par véhicule et par mois ?"


def test_a_whole_question_reaches_the_keyword_ranking(indexed: db.Connection) -> None:
    hybrid = search(indexed, CEO, QUESTION, HashEmbedder(), k=20)
    dense = search(indexed, CEO, QUESTION, HashEmbedder(), k=20, sparse=False)
    assert [h.chunk_id for h in hybrid] != [h.chunk_id for h in dense]


def test_a_question_of_stop_words_only_still_searches(indexed: db.Connection) -> None:
    assert len(search(indexed, CEO, "le la les", HashEmbedder(), k=3)) == 3
