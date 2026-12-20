# Changelog

## 0.1.0 - 2026-12-20

First release.

- Hybrid search (vectors and full text) where Postgres row-level security decides, inside the
  query that ranks, what each person may read. Fails closed.
- Cited answers from a local model or Claude, a refusal when nothing readable answers, and a
  front with a user switcher.
- Incremental ingestion: a removed right is gone from search as soon as it commits.
- Synthetic corpus 1.1.0: 385 documents in French and English, 61 people, with hard cases.
- Evaluations replayed offline: 0 leaks, 13 of 13 refusals and no injection followed on the
  first set; a second set of harder paraphrases and subtler injections.
