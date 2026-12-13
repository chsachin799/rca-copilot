# Phase 2 Retrieval Evaluation (dev split, n=20)

| Chunking | Variant | Chunks | Recall@1 | Recall@3 | Recall@5 | MRR |
|---|---|---:|---:|---:|---:|---:|
| fixed | bm25 | 59 | 0.45 | 0.70 | 0.80 | 0.60 |
| fixed | vector | 59 | 0.35 | 0.70 | 0.80 | 0.52 |
| fixed | hybrid | 59 | 0.40 | 0.70 | 0.70 | 0.54 |
| fixed | hybrid+rerank | 59 | 0.70 | 0.75 | 0.95 | 0.76 |
| heading_aware | bm25 | 82 | 0.45 | 0.65 | 0.80 | 0.58 |
| heading_aware | vector | 82 | 0.45 | 0.60 | 0.75 | 0.55 |
| heading_aware | hybrid | 82 | 0.40 | 0.60 | 0.75 | 0.54 |
| heading_aware | hybrid+rerank | 82 | 0.60 | 0.85 | 0.90 | 0.71 |
