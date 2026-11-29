"""Latency p50 / p95 per tool (run_sql with SQL, search_tickets, account_health), in-process.
Needs a built lakehouse. NL-to-SQL latency comes from run_nl2sql_eval.py (it depends on the LLM).
"""
from __future__ import annotations

import json
import os
import pathlib
import statistics

from gtm_ai.tools import GtmTools

ROOT = pathlib.Path(__file__).resolve().parents[2]


def pct(xs, p):
    xs = sorted(xs)
    return round(xs[int(p * (len(xs) - 1))], 2)


def main(n: int = 200) -> None:
    os.environ.setdefault("GTM_LLM_DISABLED", "1")
    t = GtmTools.from_env(os.environ.get("GTM_LAKEHOUSE", ROOT / "lakehouse"))
    for i in range(n):
        t.run_sql("SELECT health_band, COUNT(*) FROM gold.account_health GROUP BY health_band")
        t.search_tickets(["SSO login loop", "invoice looks wrong", "export fails"][i % 3])
        t.account_health(1 + i % 50)
    out = {k: {"n": len(v), "p50_ms": round(statistics.median(v), 2), "p95_ms": pct(v, 0.95)}
           for k, v in t.timings.items()}
    print(json.dumps(out, indent=2))
    (ROOT / "results" / "ai_tool_latency.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
