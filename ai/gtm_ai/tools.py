"""The three tools an assistant gets: run_sql, search_tickets, account_health.

One implementation, two front doors: the MCP server (mcp_server.py) and the REST API
(serving/gtm_api/rest_app.py, /v1/tools/*). Every call is timed so latency can be reported per tool.
"""
from __future__ import annotations

import os
import pathlib
import time
from collections import defaultdict

from .corpus import help_center_docs
from .llm import ChatLLM, OpenAICompatLLM
from .nl2sql import NL2SQLAgent
from .rag import HybridRetriever, HashingEmbedder
from .sqlengine import LakehouseSQL, UnsafeSQL


class GtmTools:
    def __init__(self, engine: LakehouseSQL, retriever: HybridRetriever, llm: ChatLLM | None = None):
        self.engine = engine
        self.retriever = retriever
        self.agent = NL2SQLAgent(engine, llm) if llm is not None else None
        self.timings: dict[str, list[float]] = defaultdict(list)

    @classmethod
    def from_env(cls, lakehouse: str | pathlib.Path) -> "GtmTools":
        engine = LakehouseSQL.from_lakehouse(lakehouse)
        docs = help_center_docs() + ticket_docs(engine)
        if os.environ.get("GTM_EMBEDDER", "minilm") == "hashing":
            embedder = HashingEmbedder()
        else:
            from .rag import MiniLMEmbedder
            embedder = MiniLMEmbedder()
        store = None
        if dsn := os.environ.get("GTM_PG_DSN"):
            from .rag import PgVectorStore
            store = PgVectorStore(dsn, embedder.dim)
        llm = OpenAICompatLLM() if os.environ.get("GTM_LLM_DISABLED") != "1" else None
        return cls(engine, HybridRetriever(docs, embedder, store), llm)

    def _timed(self, name: str, t0: float) -> float:
        ms = (time.perf_counter() - t0) * 1000
        self.timings[name].append(ms)
        return round(ms, 2)

    def run_sql(self, sql: str = "", question: str | None = None) -> dict:
        """Run a read-only SQL query, or (with `question` and an LLM) turn the question into SQL first."""
        t0 = time.perf_counter()
        if question and not sql:
            if self.agent is None:
                return {"error": "no LLM configured for natural language questions"}
            r = self.agent.ask(question)
            out = {"sql": r.sql, "columns": r.columns, "rows": r.rows, "attempts": r.attempts,
                   "errors": r.errors, "ok": r.ok}
        else:
            try:
                out = {"sql": sql, **self.engine.query(sql), "ok": True}
            except UnsafeSQL as e:
                out = {"sql": sql, "ok": False, "error": f"rejected: {e}"}
            except Exception as e:
                out = {"sql": sql, "ok": False, "error": str(e)}
        out["ms"] = self._timed("run_sql", t0)
        return out

    def search_tickets(self, query: str, k: int = 5) -> dict:
        """Hybrid (BM25 + vector) search over help-center docs, resolution notes and tickets."""
        t0 = time.perf_counter()
        hits = self.retriever.search(query, k)
        res = [{"doc_id": d["doc_id"], "source": d["source"], "title": d["title"], "text": d["text"][:400]}
               for d in hits]
        return {"query": query, "results": res, "ms": self._timed("search_tickets", t0)}

    def account_health(self, account_id: int) -> dict:
        """Health score and its inputs for one account, from gold.account_health."""
        t0 = time.perf_counter()
        out = self.engine.query(f"SELECT * FROM gold.account_health WHERE account_id = {int(account_id)}")
        row = dict(zip(out["columns"], out["rows"][0])) if out["rows"] else None
        return {"account": row, "found": row is not None, "ms": self._timed("account_health", t0)}


def ticket_docs(engine: LakehouseSQL, limit: int = 5000) -> list[dict]:
    if "silver.support_tickets" not in engine.tables():
        return []
    out = engine.conn.execute(
        "SELECT ticket_id, product, priority, status, subject, body FROM silver.support_tickets "
        f"ORDER BY ticket_id DESC LIMIT {int(limit)}").fetchall()
    return [{"doc_id": f"ticket-{r[0]}", "source": "ticket", "product": r[1],
             "title": f"Ticket {r[0]} ({r[1]}, {r[2]}, {r[3]}): {r[4]}", "text": r[5]} for r in out]
