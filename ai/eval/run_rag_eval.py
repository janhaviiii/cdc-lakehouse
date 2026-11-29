"""Retrieval quality on the labelled set: recall@5 and MRR, vector-only vs BM25-only vs hybrid.

Uses only the 50 help-center docs (labels refer to them), so it needs no lakehouse and no LLM.
Embedder: all-MiniLM-L6-v2 by default; set GTM_EMBEDDER=hashing to run with no model download.
"""
from __future__ import annotations

import json
import os
import pathlib
import statistics

from gtm_ai.corpus import EVAL, help_center_docs
from gtm_ai.rag import HashingEmbedder, HybridRetriever, mrr, recall_at_k

ROOT = pathlib.Path(__file__).resolve().parents[2]


def main() -> None:
    if os.environ.get("GTM_EMBEDDER") == "hashing":
        emb, name = HashingEmbedder(), "hashing-384"
    else:
        from gtm_ai.rag import MiniLMEmbedder
        emb, name = MiniLMEmbedder(), "all-MiniLM-L6-v2"
    r = HybridRetriever(help_center_docs(), emb)
    report = {"embedder": name, "n_questions": len(EVAL), "n_docs": len(r.docs), "modes": {}}
    for mode in ("vector", "bm25", "hybrid"):
        rec, rr = [], []
        for q, rel in EVAL:
            ranked = [d["doc_id"] for d in r.search(q, k=20, mode=mode)]
            rec.append(recall_at_k(ranked, rel, 5))
            rr.append(mrr(ranked, rel))
        report["modes"][mode] = {"recall@5": round(statistics.mean(rec), 3), "mrr": round(statistics.mean(rr), 3)}
    print(json.dumps(report, indent=2))
    (ROOT / "results" / "ai_rag_eval.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
