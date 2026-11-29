"""Natural language -> SQL over the lakehouse.

Steps:
 1. Schema retrieval: rank tables by BM25 over "name + columns + description"; keep the top few.
 2. Prompt the LLM with only those tables (smaller prompt, fewer wrong joins).
 3. Read-only guard + execute.
 4. Self-correction: on any error, send the error back and ask for a fixed query (max N tries).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .llm import ChatLLM
from .sqlengine import LakehouseSQL
from .text import BM25

TABLE_NOTES = {
    "gold.account_health": "One row per account. health_score 0-100 and health_band (healthy, watch, at_risk), "
                           "open pipeline amount, won and lost deals, open and SLA-breached tickets.",
    "gold.pipeline_daily": "Sales pipeline by stage per expected close day: opportunity_count, total_amount, "
                           "weighted_amount. Stages: prospecting, qualification, proposal, negotiation, "
                           "closed_won, closed_lost.",
    "gold.ticket_sla": "Support ticket backlog and SLA breach per product: open_backlog, sla_breached, "
                       "breach_rate_pct, avg_resolution_hours.",
    "silver.accounts": "Current CRM accounts: name, industry, region (NA, EMEA, APAC, LATAM), "
                       "segment (SMB, MidMarket, Enterprise), employee_count, annual_revenue.",
    "silver.contacts": "Current contacts per account: name, email, title, lifecycle_stage (lead, mql, sql, customer).",
    "silver.opportunities": "Current opportunities (deals): account_id, owner (sales rep), stage, amount, close_date.",
    "silver.support_tickets": "Current support tickets: product, priority (low, normal, high, urgent), "
                              "status (open, pending, resolved, closed), subject, body, created_at, "
                              "sla_due_at, resolved_at.",
}

SYSTEM = """You translate questions about sales, marketing and support data into ONE SQLite SELECT query.
Rules:
- Use only the tables and columns listed. Always write schema-qualified names like gold.account_health.
- Read-only: SELECT or WITH only. No comments. No semicolons.
- Dates and timestamps are ISO-8601 text; compare them as text or with date().
- Return only the SQL inside a ```sql block."""


@dataclass
class NL2SQLResult:
    question: str
    sql: str | None
    columns: list[str] = field(default_factory=list)
    rows: list[list] = field(default_factory=list)
    attempts: int = 0
    errors: list[str] = field(default_factory=list)
    tables_used: list[str] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def ok(self) -> bool:
        return self.sql is not None and len(self.errors) < self.attempts  # last try succeeded


def extract_sql(text: str) -> str:
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.S | re.I)
    return (m.group(1) if m else text).strip().rstrip(";").strip()


class SchemaRetriever:
    def __init__(self, tables: dict[str, list[str]], notes: dict[str, str] = TABLE_NOTES):
        self.names = sorted(tables)
        self.cards = {n: f"{n}({', '.join(tables[n])})" + (f" -- {notes[n]}" if n in notes else "")
                      for n in self.names}
        self.bm25 = BM25([f"{n} {self.cards[n]}" for n in self.names])

    def retrieve(self, question: str, k: int = 3) -> list[str]:
        hits = [self.names[i] for i, _ in self.bm25.top(question, k)]
        return hits or self.names[:k]


class NL2SQLAgent:
    def __init__(self, engine: LakehouseSQL, llm: ChatLLM, max_attempts: int = 3, top_tables: int = 3):
        self.engine = engine
        self.llm = llm
        self.max_attempts = max_attempts
        self.top_tables = top_tables
        self.schema = SchemaRetriever(engine.tables())

    def ask(self, question: str, self_correct: bool = True) -> NL2SQLResult:
        t0 = time.perf_counter()
        tables = self.schema.retrieve(question, self.top_tables)
        schema_txt = "\n".join(self.schema.cards[t] for t in tables)
        messages = [{"role": "system", "content": SYSTEM},
                    {"role": "user", "content": f"Tables:\n{schema_txt}\n\nQuestion: {question}"}]
        res = NL2SQLResult(question=question, sql=None, tables_used=tables)
        tries = self.max_attempts if self_correct else 1
        for attempt in range(1, tries + 1):
            res.attempts = attempt
            sql = extract_sql(self.llm.chat(messages))
            res.sql = sql
            try:
                out = self.engine.query(sql)
                res.columns, res.rows = out["columns"], out["rows"]
                break
            except Exception as e:  # sqlite errors and guard errors both go back to the model
                res.errors.append(f"{type(e).__name__}: {e}")
                messages += [{"role": "assistant", "content": f"```sql\n{sql}\n```"},
                             {"role": "user", "content": f"That query failed: {e}\n"
                                                         "Fix it. Return only the corrected SQL."}]
        res.seconds = round(time.perf_counter() - t0, 3)
        return res
