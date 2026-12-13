"""Lightweight zero-torch reranker combining lexical overlap, heading match, and RRF score."""

from __future__ import annotations

from dataclasses import dataclass

from rag.chunker import Chunk
from rag.embeddings import tokenize


@dataclass
class ScoredChunk:
    """Retrieved chunk paired with retrieval/rerank score and stage ranks."""

    chunk: Chunk
    score: float
    bm25_rank: int | None = None
    vector_rank: int | None = None


class LightReranker:
    """Deterministic zero-torch reranker boosting heading, fault-area, and bigram matches."""

    def rerank(
        self,
        query: str,
        candidates: list[ScoredChunk],
        *,
        top_k: int = 5,
    ) -> list[ScoredChunk]:
        q_tokens = tokenize(query)
        q_set = set(q_tokens)
        q_bigrams = {
            f"{q_tokens[i]}_{q_tokens[i + 1]}" for i in range(max(0, len(q_tokens) - 1))
        }

        rescored: list[ScoredChunk] = []
        for item in candidates:
            chunk = item.chunk
            doc_tokens = tokenize(chunk.text)
            doc_set = set(doc_tokens)
            heading_set = set(tokenize(f"{chunk.heading} {chunk.doc_id} {chunk.fault_area}"))

            token_overlap = len(q_set & doc_set) / max(1, len(q_set))
            heading_overlap = len(q_set & heading_set) / max(1, len(q_set))
            doc_bigrams = {
                f"{doc_tokens[i]}_{doc_tokens[i + 1]}" for i in range(max(0, len(doc_tokens) - 1))
            }
            bigram_overlap = len(q_bigrams & doc_bigrams) / max(1, len(q_bigrams))
            doc_type_bonus = 0.08 if chunk.doc_type == "runbook" else 0.0

            final_score = (
                item.score
                + 0.35 * token_overlap
                + 0.45 * heading_overlap
                + 0.25 * bigram_overlap
                + doc_type_bonus
            )
            rescored.append(
                ScoredChunk(
                    chunk=chunk,
                    score=round(final_score, 6),
                    bm25_rank=item.bm25_rank,
                    vector_rank=item.vector_rank,
                )
            )

        rescored.sort(key=lambda c: c.score, reverse=True)
        return rescored[:top_k]
