"""Retrieval-augmented answers over support text: help-center docs, resolution notes, live tickets.

Retrieval = BM25 (keywords) + vector search (embeddings), fused with Reciprocal Rank Fusion.
Vector store: pgvector in the same Postgres (prod) or an in-memory NumPy store (tests / offline).
Embeddings: sentence-transformers all-MiniLM-L6-v2 (384 dims), or a hashing embedder for tests.
"""
from __future__ import annotations

import hashlib
import re
import time
from typing import Protocol

import numpy as np

from .llm import ChatLLM
from .text import BM25, tokens

# --------------------------------------------------------------------------- embeddings


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> np.ndarray: ...


class MiniLMEmbedder:
    """sentence-transformers/all-MiniLM-L6-v2 from Hugging Face. Optional dependency (`uv sync --extra ai`)."""

    def __init__(self, name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        from sentence_transformers import SentenceTransformer  # heavy import, keep lazy

        self.model = SentenceTransformer(name, device="cpu")
        self.dim = self.model.get_sentence_embedding_dimension()

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True), dtype=np.float32)


class HashingEmbedder:
    """Feature hashing of words and character 3-grams. No model download. Good enough for tests."""

    def __init__(self, dim: int = 384):
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            feats = tokens(t)
            feats += [w[j:j + 3] for w in feats for j in range(max(1, len(w) - 2))]
            for f in feats:
                h = int(hashlib.md5(f.encode()).hexdigest(), 16)
                out[i, h % self.dim] += 1.0 if (h >> 64) & 1 else -1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1, norms)

# --------------------------------------------------------------------------- vector stores


class InMemoryVectorStore:
    def __init__(self):
        self.ids: list[str] = []
        self.mat = np.zeros((0, 0), dtype=np.float32)

    def upsert(self, ids: list[str], vecs: np.ndarray) -> None:
        self.ids += ids
        self.mat = vecs if self.mat.size == 0 else np.vstack([self.mat, vecs])

    def search(self, vec: np.ndarray, k: int) -> list[tuple[str, float]]:
        sims = self.mat @ vec
        order = np.argsort(-sims)[:k]
        return [(self.ids[i], float(sims[i])) for i in order]


class PgVectorStore:
    """pgvector table in the source Postgres. Cosine distance with an HNSW index."""

    def __init__(self, dsn: str, dim: int, table: str = "ai_docs"):
        import psycopg

        self.conn = psycopg.connect(dsn, autocommit=True)
        self.table = table
        self.conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        self.conn.execute(f"CREATE TABLE IF NOT EXISTS {table} (doc_id TEXT PRIMARY KEY, "
                          f"embedding vector({dim}) NOT NULL)")
        self.conn.execute(f"CREATE INDEX IF NOT EXISTS {table}_hnsw ON {table} "
                          f"USING hnsw (embedding vector_cosine_ops)")

    @staticmethod
    def _lit(v: np.ndarray) -> str:
        return "[" + ",".join(f"{x:.6f}" for x in v) + "]"

    def upsert(self, ids: list[str], vecs: np.ndarray) -> None:
        with self.conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO {self.table} (doc_id, embedding) VALUES (%s, %s::vector) "
                f"ON CONFLICT (doc_id) DO UPDATE SET embedding = EXCLUDED.embedding",
                [(i, self._lit(v)) for i, v in zip(ids, vecs)])

    def search(self, vec: np.ndarray, k: int) -> list[tuple[str, float]]:
        rows = self.conn.execute(
            f"SELECT doc_id, 1 - (embedding <=> %s::vector) FROM {self.table} "
            f"ORDER BY embedding <=> %s::vector LIMIT %s", [self._lit(vec), self._lit(vec), k]).fetchall()
        return [(r[0], float(r[1])) for r in rows]

# --------------------------------------------------------------------------- retriever


def rrf(rankings: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion: score = sum over rankings of 1 / (k + rank)."""
    score: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, 1):
            score[doc_id] = score.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(score.items(), key=lambda x: -x[1])


class HybridRetriever:
    def __init__(self, docs: list[dict], embedder: Embedder, store=None):
        self.docs = {d["doc_id"]: d for d in docs}
        self.order = [d["doc_id"] for d in docs]
        self.embedder = embedder
        self.store = store or InMemoryVectorStore()
        texts = [f"{d['title']}. {d['text']}" for d in docs]
        self.bm25 = BM25(texts)
        self.store.upsert(self.order, embedder.embed(texts))

    def search(self, query: str, k: int = 5, mode: str = "hybrid") -> list[dict]:
        depth = max(20, k)
        vec_ids = [i for i, _ in self.store.search(self.embedder.embed([query])[0], depth)]
        if mode == "vector":
            ranked = vec_ids
        else:
            bm_ids = [self.order[i] for i, _ in self.bm25.top(query, depth)]
            ranked = [i for i, _ in rrf([vec_ids, bm_ids])] if mode == "hybrid" else bm_ids
        return [self.docs[i] for i in ranked[:k]]


ANSWER_SYSTEM = """You are a support assistant. Answer with the context only.
Cite every fact with the doc id in square brackets, like [kb-003]. If the context does not answer the
question, say you do not know. Keep it under 80 words."""


def answer(question: str, retriever: HybridRetriever, llm: ChatLLM, k: int = 5) -> dict:
    t0 = time.perf_counter()
    hits = retriever.search(question, k)
    context = "\n".join(f"[{d['doc_id']}] {d['title']}: {d['text']}" for d in hits)
    text = llm.chat([{"role": "system", "content": ANSWER_SYSTEM},
                     {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {question}"}])
    cited = [c for c in dict.fromkeys(re.findall(r"\[([a-z]+-\d+)\]", text)) if c in retriever.docs]
    return {"answer": text, "citations": cited, "retrieved": [d["doc_id"] for d in hits],
            "seconds": round(time.perf_counter() - t0, 3)}


def recall_at_k(ranked: list[str], relevant: list[str], k: int = 5) -> float:
    return len(set(ranked[:k]) & set(relevant)) / len(relevant)


def mrr(ranked: list[str], relevant: list[str]) -> float:
    for i, d in enumerate(ranked, 1):
        if d in relevant:
            return 1.0 / i
    return 0.0
