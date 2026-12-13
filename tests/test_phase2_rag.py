"""Unit tests for Phase 2 RAG pipeline and retrieval eval."""

from __future__ import annotations

import json
from pathlib import Path

from evals.retrieval_eval import run_retrieval_eval
from rag import (
    DEFAULT_KNOWLEDGE_DIR,
    FastEmbedEmbedder,
    HybridRetriever,
    load_and_chunk_corpus,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_knowledge_corpus_counts_and_chunking() -> None:
    runbooks = list((DEFAULT_KNOWLEDGE_DIR / "runbooks").glob("*.md"))
    incidents = list((DEFAULT_KNOWLEDGE_DIR / "incidents").glob("*.md"))
    postmortems = list((DEFAULT_KNOWLEDGE_DIR / "postmortems").glob("*.md"))
    assert 15 <= len(runbooks) <= 20
    assert len(incidents) >= 10
    assert 3 <= len(postmortems) <= 5

    fixed = load_and_chunk_corpus(DEFAULT_KNOWLEDGE_DIR, strategy="fixed")
    heading = load_and_chunk_corpus(DEFAULT_KNOWLEDGE_DIR, strategy="heading_aware")
    assert len(fixed) > 0
    assert len(heading) > 0
    assert all(c.heading for c in heading)


def test_hybrid_retriever_modes_and_metadata_filters() -> None:
    retriever = HybridRetriever(DEFAULT_KNOWLEDGE_DIR, chunk_strategy="heading_aware")

    bm25_hits = retriever.search("db pool exhausted PoolTimeout", top_k=3, mode="bm25")
    assert bm25_hits
    assert bm25_hits[0].chunk.doc_id in ("rb-db-pool-exhaustion", "rb-checkout-postgres-timeouts")

    vec_hits = retriever.search("db pool exhausted PoolTimeout", top_k=3, mode="vector")
    assert vec_hits

    hyb_hits = retriever.search(
        "db pool exhausted PoolTimeout",
        top_k=3,
        mode="hybrid",
        use_reranker=True,
        service="checkout",
        doc_type="runbook",
    )
    assert hyb_hits
    assert all(h.chunk.doc_type == "runbook" for h in hyb_hits)
    assert all(h.chunk.service in ("checkout", "all") for h in hyb_hits)


def test_fastembed_graceful_fallback_without_download() -> None:
    emb = FastEmbedEmbedder()
    mat = emb.embed_documents(["checkout db pool exhausted", "payment latency spike"])
    assert mat.shape[0] == 2
    q = emb.embed_query("db pool")
    assert q.shape[0] == mat.shape[1]


def test_retrieval_eval_generates_json_and_md(tmp_path: Path) -> None:
    payload = run_retrieval_eval(results_dir=tmp_path)
    assert payload["split"] == "dev"
    assert payload["num_scenarios"] == 20
    assert len(payload["results"]) == 8  # 2 chunking x 4 retrieval variants

    json_file = tmp_path / "retrieval_eval.json"
    md_file = tmp_path / "retrieval_eval.md"
    assert json_file.exists()
    assert md_file.exists()
    loaded = json.loads(json_file.read_text(encoding="utf-8"))
    assert loaded["results"][0]["recall_at_5"] >= 0.0
