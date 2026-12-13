"""Hybrid RAG package (chunking, local embeddings, vector store, BM25 + RRF, reranker)."""

from rag.chunker import Chunk, ChunkStrategy, load_and_chunk_corpus
from rag.embeddings import FastEmbedEmbedder, TfidfEmbedder, build_embedder
from rag.reranker import LightReranker, ScoredChunk
from rag.retriever import DEFAULT_KNOWLEDGE_DIR, HybridRetriever, RetrievalMode
from rag.store import InMemoryVectorStore, PgVectorStore

__all__ = [
    "Chunk",
    "ChunkStrategy",
    "DEFAULT_KNOWLEDGE_DIR",
    "FastEmbedEmbedder",
    "HybridRetriever",
    "InMemoryVectorStore",
    "LightReranker",
    "PgVectorStore",
    "RetrievalMode",
    "ScoredChunk",
    "TfidfEmbedder",
    "build_embedder",
    "load_and_chunk_corpus",
]
