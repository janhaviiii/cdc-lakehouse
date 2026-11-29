"""Reconciliation: does the streaming gold equal the batch gold, and silver equal the snapshot?

Compares with EXCEPT ALL in both directions (so duplicates count) and writes a JSON report.
Run after: live traffic stopped, the stream caught up, and `make batch` finished.
"""
from __future__ import annotations

import argparse
import json
import pathlib

from pyspark.sql import SparkSession

ROOT = pathlib.Path(__file__).resolve().parents[1]
TABLES = [t for t in json.loads((ROOT / "schema" / "tables.json").read_text()) if not t.startswith("_")]
GOLD = ["pipeline_daily", "ticket_sla", "account_health"]


def diff(spark, left: str, right: str, cols: list[str]) -> dict:
    sel = ", ".join(cols)
    l_only = spark.sql(f"SELECT {sel} FROM {left} EXCEPT ALL SELECT {sel} FROM {right}").count()
    r_only = spark.sql(f"SELECT {sel} FROM {right} EXCEPT ALL SELECT {sel} FROM {left}").count()
    return {"left": left, "right": right, "left_rows": spark.table(left).count(),
            "right_rows": spark.table(right).count(), "only_in_left": l_only,
            "only_in_right": r_only, "match": l_only == 0 and r_only == 0}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=str(ROOT / "results" / "reconciliation.json"))
    a = p.parse_args()
    spark = SparkSession.builder.appName("gtm-reconcile").enableHiveSupport().getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    report = {"silver_vs_snapshot": [], "gold_stream_vs_batch": []}
    for t in TABLES:
        cols = [c for c, _ in json.loads((ROOT / "schema" / "tables.json").read_text())[t]["columns"]]
        report["silver_vs_snapshot"].append(diff(spark, f"silver.{t}", f"raw.{t}", cols))
    for g in GOLD:
        cols = spark.table(f"gold_batch.{g}").columns
        report["gold_stream_vs_batch"].append(diff(spark, f"gold.{g}", f"gold_batch.{g}", cols))
    report["all_match"] = all(r["match"] for k in ("silver_vs_snapshot", "gold_stream_vs_batch")
                              for r in report[k])
    pathlib.Path(a.out).write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    spark.stop()


if __name__ == "__main__":
    main()
