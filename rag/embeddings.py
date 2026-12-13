"""Lightweight local embedders (optional ONNX fastembed + deterministic TF-IDF fallback)."""

from __future__ import annotations

import math
import re
from typing import Protocol

import numpy as np

TOKEN_RE = re.compile(r"[a-z0-9_]+")


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric/underscore tokenizer shared across BM25 and TF-IDF."""
    return TOKEN_RE.findall(text.lower())


class Embedder(Protocol):
    """Dense vector embedder interface."""

    name: str
    dim: int

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...
    def embed_query(self, text: str) -> np.ndarray: ...


class TfidfEmbedder:
    """Zero-download, zero-torch deterministic TF-IDF dense embedder."""

    name = "tfidf-local"

    def __init__(self, max_vocab: int = 512) -> None:
        self.max_vocab = max_vocab
        self.vocab: dict[str, int] = {}
        self.idf: np.ndarray = np.ones(1, dtype=np.float32)
        self.dim: int = 1

    def fit(self, texts: list[str]) -> None:
        df: dict[str, int] = {}
        for txt in texts:
            for tok in set(tokenize(txt)):
                df[tok] = df.get(tok, 0) + 1
        # Sort by document frequency (descending) then alphabetically for determinism
        sorted_tokens = sorted(df.items(), key=lambda kv: (-kv[1], kv[0]))[: self.max_vocab]
        self.vocab = {tok: idx for idx, (tok, _) in enumerate(sorted_tokens)}
        self.dim = max(1, len(self.vocab))
        n_docs = max(1, len(texts))
        idf_vals = np.ones(self.dim, dtype=np.float32)
        for tok, idx in self.vocab.items():
            idf_vals[idx] = math.log((1.0 + n_docs) / (1.0 + df[tok])) + 1.0
        self.idf = idf_vals

    def _encode_one(self, text: str) -> np.ndarray:
        vec = np.zeros(self.dim, dtype=np.float32)
        tokens = tokenize(text)
        if not tokens or not self.vocab:
            return vec
        counts: dict[int, int] = {}
        for tok in tokens:
            idx = self.vocab.get(tok)
            if idx is not None:
                counts[idx] = counts.get(idx, 0) + 1
        for idx, cnt in counts.items():
            vec[idx] = (1.0 + math.log(cnt)) * float(self.idf[idx])
        norm = float(np.linalg.norm(vec))
        if norm > 0.0:
            vec /= norm
        return vec

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        self.fit(texts)
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        return np.vstack([self._encode_one(t) for t in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._encode_one(text)


class FastEmbedEmbedder:
    """Optional light ONNX embedder (`fastembed`), automatically falling back to TF-IDF."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        self.model_name = model_name
        self._model = None
        self._fallback = TfidfEmbedder()
        self.name = f"fastembed:{model_name}"
        self.dim = 384

        try:
            from fastembed import TextEmbedding  # type: ignore[import-not-found]

            self._model = TextEmbedding(model_name=model_name)
        except Exception:  # noqa: BLE001
            self._model = None
            self.name = self._fallback.name

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        if self._model is None:
            mat = self._fallback.embed_documents(texts)
            self.dim = self._fallback.dim
            return mat
        vecs = np.array(list(self._model.embed(texts)), dtype=np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        vecs = vecs / norms
        self.dim = int(vecs.shape[1]) if vecs.ndim == 2 else 384
        return vecs

    def embed_query(self, text: str) -> np.ndarray:
        if self._model is None:
            return self._fallback.embed_query(text)
        vec = np.array(next(iter(self._model.embed([text]))), dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 0 else vec


def build_embedder(*, prefer_fastembed: bool = False) -> Embedder:
    """Build ONNX fastembed when requested & available, else zero-download TF-IDF."""
    if prefer_fastembed:
        emb = FastEmbedEmbedder()
        if emb._model is not None:
            return emb
    return TfidfEmbedder()
