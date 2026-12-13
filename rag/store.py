"""Vector storage backends: in-process cosine index (default/CI) and pgvector adapter."""

from __future__ import annotations

import json
from typing import Protocol

import numpy as np

from rag.chunker import Chunk


def matches_filters(
    chunk: Chunk,
    *,
    service: str | None = None,
    doc_type: str | None = None,
    fault_area: str | None = None,
) -> bool:
    """Check metadata filters; service='all' chunks match any concrete service query."""
    if service and service != "all" and chunk.service not in (service, "all"):
        return False
    if doc_type and chunk.doc_type != doc_type:
        return False
    if fault_area and chunk.fault_area != fault_area:
        return False
    return True


class VectorStore(Protocol):
    """Common interface for in-memory and pgvector backends."""

    def index(self, chunks: list[Chunk], embeddings: np.ndarray) -> None: ...
    def search(
        self,
        query_embedding: np.ndarray,
        *,
        top_k: int = 10,
        service: str | None = None,
        doc_type: str | None = None,
        fault_area: str | None = None,
    ) -> list[tuple[Chunk, float]]: ...


class InMemoryVectorStore:
    """Fast NumPy cosine similarity index for replay mode, CI, and 8 GB laptops."""

    def __init__(self) -> None:
        self.chunks: list[Chunk] = []
        self.embeddings: np.ndarray = np.zeros((0, 1), dtype=np.float32)

    def index(self, chunks: list[Chunk], embeddings: np.ndarray) -> None:
        self.chunks = list(chunks)
        self.embeddings = embeddings.astype(np.float32, copy=False)

    def search(
        self,
        query_embedding: np.ndarray,
        *,
        top_k: int = 10,
        service: str | None = None,
        doc_type: str | None = None,
        fault_area: str | None = None,
    ) -> list[tuple[Chunk, float]]:
        if not self.chunks or self.embeddings.shape[0] == 0:
            return []
        scores = self.embeddings @ query_embedding.astype(np.float32, copy=False)
        pairs: list[tuple[Chunk, float]] = []
        for idx, chunk in enumerate(self.chunks):
            if not matches_filters(
                chunk,
                service=service,
                doc_type=doc_type,
                fault_area=fault_area,
            ):
                continue
            pairs.append((chunk, float(scores[idx])))
        pairs.sort(key=lambda item: item[1], reverse=True)
        return pairs[:top_k]


class PgVectorStore:
    """Optional Postgres + pgvector backend (requires running pgvector/pgvector:pg16)."""

    def __init__(self, database_url: str, table_name: str = "knowledge_chunks") -> None:
        self.database_url = database_url
        self.table_name = table_name

    def index(self, chunks: list[Chunk], embeddings: np.ndarray) -> None:
        import psycopg

        if not chunks:
            return
        dim = int(embeddings.shape[1])
        with psycopg.connect(self.database_url) as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {self.table_name} (
                    chunk_id TEXT PRIMARY KEY,
                    doc_id TEXT NOT NULL,
                    doc_type TEXT NOT NULL,
                    service TEXT NOT NULL,
                    fault_area TEXT NOT NULL,
                    heading TEXT NOT NULL,
                    text TEXT NOT NULL,
                    source_path TEXT NOT NULL,
                    embedding vector({dim}) NOT NULL
                )
                """
            )
            conn.execute(f"TRUNCATE TABLE {self.table_name}")
            for chunk, vec in zip(chunks, embeddings, strict=True):
                vec_lit = json.dumps([round(float(x), 6) for x in vec.tolist()])
                conn.execute(
                    f"""
                    INSERT INTO {self.table_name} (
                        chunk_id, doc_id, doc_type, service,
                        fault_area, heading, text, source_path, embedding
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                    """,
                    (
                        chunk.chunk_id,
                        chunk.doc_id,
                        chunk.doc_type,
                        chunk.service,
                        chunk.fault_area,
                        chunk.heading,
                        chunk.text,
                        chunk.source_path,
                        vec_lit,
                    ),
                )
            conn.commit()

    def search(
        self,
        query_embedding: np.ndarray,
        *,
        top_k: int = 10,
        service: str | None = None,
        doc_type: str | None = None,
        fault_area: str | None = None,
    ) -> list[tuple[Chunk, float]]:
        import psycopg

        clauses = ["1=1"]
        params: list[object] = []
        if service and service != "all":
            clauses.append("service IN (%s, 'all')")
            params.append(service)
        if doc_type:
            clauses.append("doc_type = %s")
            params.append(doc_type)
        if fault_area:
            clauses.append("fault_area = %s")
            params.append(fault_area)

        vec_lit = json.dumps([round(float(x), 6) for x in query_embedding.tolist()])
        sql = (
            f"SELECT chunk_id, doc_id, doc_type, service, fault_area, heading, text, source_path, "
            f"1 - (embedding <=> %s::vector) AS similarity "
            f"FROM {self.table_name} "
            f"WHERE {' AND '.join(clauses)} "
            f"ORDER BY embedding <=> %s::vector LIMIT %s"
        )
        full_params = [vec_lit, *params, vec_lit, top_k]
        with psycopg.connect(self.database_url) as conn:
            rows = conn.execute(sql, full_params).fetchall()
        return [
            (
                Chunk(
                    chunk_id=r[0],
                    doc_id=r[1],
                    doc_type=r[2],
                    service=r[3],
                    fault_area=r[4],
                    heading=r[5],
                    text=r[6],
                    source_path=r[7],
                ),
                float(r[8]),
            )
            for r in rows
        ]
