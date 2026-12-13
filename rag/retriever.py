"""Hybrid RAG retriever: BM25 + vector search fused via RRF with optional LightReranker."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from rank_bm25 import BM25Okapi

from rag.chunker import Chunk, ChunkStrategy, load_and_chunk_corpus
from rag.embeddings import Embedder, build_embedder, tokenize
from rag.reranker import LightReranker, ScoredChunk
from rag.store import InMemoryVectorStore, VectorStore, matches_filters

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_KNOWLEDGE_DIR = REPO_ROOT / "knowledge"
RetrievalMode = Literal["bm25", "vector", "hybrid"]


class HybridRetriever:
    """Indexes knowledge/*.md and supports BM25, vector, hybrid (RRF), and reranking."""

    def __init__(
        self,
        knowledge_dir: Path = DEFAULT_KNOWLEDGE_DIR,
        *,
        chunk_strategy: ChunkStrategy = "heading_aware",
        embedder: Embedder | None = None,
        vector_store: VectorStore | None = None,
        rrf_k: int = 60,
    ) -> None:
        self.knowledge_dir = knowledge_dir
        self.chunk_strategy = chunk_strategy
        self.rrf_k = rrf_k
        self.chunks: list[Chunk] = load_and_chunk_corpus(knowledge_dir, strategy=chunk_strategy)
        self.embedder = embedder or build_embedder(prefer_fastembed=False)
        self.vector_store: VectorStore = vector_store or InMemoryVectorStore()
        self.reranker = LightReranker()

        self._tokenized_corpus = [tokenize(c.text) for c in self.chunks]
        self._bm25 = BM25Okapi(self._tokenized_corpus) if self._tokenized_corpus else None
        if self.chunks:
            mat = self.embedder.embed_documents([c.text for c in self.chunks])
            self.vector_store.index(self.chunks, mat)

    def _bm25_search(
        self,
        query: str,
        *,
        top_k: int,
        service: str | None,
        doc_type: str | None,
        fault_area: str | None,
    ) -> list[tuple[Chunk, float]]:
        if self._bm25 is None:
            return []
        q_tokens = tokenize(query)
        scores = self._bm25.get_scores(q_tokens)
        results: list[tuple[Chunk, float]] = []
        for idx, chunk in enumerate(self.chunks):
            if not matches_filters(
                chunk,
                service=service,
                doc_type=doc_type,
                fault_area=fault_area,
            ):
                continue
            results.append((chunk, float(scores[idx])))
        results.sort(key=lambda item: item[1], reverse=True)
        return results[:top_k]

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        mode: RetrievalMode = "hybrid",
        use_reranker: bool = True,
        service: str | None = None,
        doc_type: str | None = None,
        fault_area: str | None = None,
    ) -> list[ScoredChunk]:
        """Search corpus with optional metadata filters and reranking."""
        pool_k = max(top_k * 4, 20)
        bm25_hits = (
            self._bm25_search(
                query,
                top_k=pool_k,
                service=service,
                doc_type=doc_type,
                fault_area=fault_area,
            )
            if mode in ("bm25", "hybrid")
            else []
        )
        vec_hits = (
            self.vector_store.search(
                self.embedder.embed_query(query),
                top_k=pool_k,
                service=service,
                doc_type=doc_type,
                fault_area=fault_area,
            )
            if mode in ("vector", "hybrid")
            else []
        )

        if mode == "bm25":
            candidates = [
                ScoredChunk(chunk=chunk, score=round(score, 6), bm25_rank=rank)
                for rank, (chunk, score) in enumerate(bm25_hits, start=1)
            ]
        elif mode == "vector":
            candidates = [
                ScoredChunk(chunk=chunk, score=round(score, 6), vector_rank=rank)
                for rank, (chunk, score) in enumerate(vec_hits, start=1)
            ]
        else:
            fused: dict[str, ScoredChunk] = {}
            for rank, (chunk, _) in enumerate(bm25_hits, start=1):
                entry = fused.setdefault(chunk.chunk_id, ScoredChunk(chunk=chunk, score=0.0))
                entry.bm25_rank = rank
                entry.score += 1.0 / (self.rrf_k + rank)
            for rank, (chunk, _) in enumerate(vec_hits, start=1):
                entry = fused.setdefault(chunk.chunk_id, ScoredChunk(chunk=chunk, score=0.0))
                entry.vector_rank = rank
                entry.score += 1.0 / (self.rrf_k + rank)
            candidates = sorted(fused.values(), key=lambda c: c.score, reverse=True)

        if use_reranker and candidates:
            return self.reranker.rerank(query, candidates[:pool_k], top_k=top_k)
        return candidates[:top_k]
