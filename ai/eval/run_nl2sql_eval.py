"""Execution accuracy of NL-to-SQL, with and without self-correction.

A prediction is correct when its result rows equal the gold SQL result rows
(as a multiset, floats rounded to 2 places, column names ignored).
Needs: a built lakehouse (make demo) and an LLM (GTM_LLM_BASE_URL / GTM_LLM_MODEL).
"""
from __future__ import annotations

import collections
import json
import os
import pathlib
import statistics

from gtm_ai.llm import OpenAICompatLLM
from gtm_ai.nl2sql import NL2SQLAgent
from gtm_ai.sqlengine import LakehouseSQL

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parents[1]


def norm(rows):
    return collections.Counter(tuple(round(v, 2) if isinstance(v, float) else v for v in r) for r in rows)


def main() -> None:
    engine = LakehouseSQL.from_lakehouse(os.environ.get("GTM_LAKEHOUSE", ROOT / "lakehouse"), max_rows=10_000)
    llm = OpenAICompatLLM()
    agent = NL2SQLAgent(engine, llm)
    qs = [json.loads(l) for l in (HERE / "nl2sql_questions.jsonl").read_text().splitlines() if l.strip()]
    report = {"model": llm.model, "n": len(qs), "modes": {}}
    for mode, sc in (("no_self_correction", False), ("self_correction", True)):
        correct, secs, details = 0, [], []
        for q in qs:
            gold = norm(engine.query(q["sql"])["rows"])
            r = agent.ask(q["question"], self_correct=sc)
            ok = r.ok and norm(r.rows) == gold
            correct += ok
            secs.append(r.seconds)
            details.append({"id": q["id"], "correct": ok, "attempts": r.attempts, "sql": r.sql, "errors": r.errors})
        report["modes"][mode] = {
            "execution_accuracy": round(correct / len(qs), 3), "correct": correct,
            "p50_s": round(statistics.median(secs), 2),
            "p95_s": round(sorted(secs)[int(0.95 * (len(secs) - 1))], 2), "details": details}
        print(mode, report["modes"][mode]["execution_accuracy"])
    (ROOT / "results" / "ai_nl2sql_eval.json").write_text(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
