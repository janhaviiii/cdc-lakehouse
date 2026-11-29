"""MERGE correctness: silver must equal Postgres after inserts, updates and deletes.

For each table: row count and an order-independent checksum (sum of md5 of a canonical row string,
mod 2^64). Timestamps are compared as epoch microseconds, decimals as fixed 2-place strings.
Run after live traffic stops and the stream has caught up.
"""
from __future__ import annotations

import argparse
import datetime as dt
import decimal
import hashlib
import json
import os
import pathlib

import psycopg
from deltalake import DeltaTable

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCHEMA = {k: v for k, v in json.loads((ROOT / "schema" / "tables.json").read_text()).items()
          if not k.startswith("_")}
EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def canon(v) -> str:
    if v is None:
        return "\\N"
    if isinstance(v, dt.datetime):
        v = v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
        return str((v - EPOCH) // dt.timedelta(microseconds=1))
    if isinstance(v, (decimal.Decimal, float)):
        return f"{decimal.Decimal(str(v)):.2f}"
    if isinstance(v, dt.date):
        return v.isoformat()
    return str(v)


def checksum(rows) -> int:
    total = 0
    for r in rows:
        total += int(hashlib.md5("|".join(canon(v) for v in r).encode()).hexdigest()[:16], 16)
    return total % (1 << 64)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--dsn", default=os.environ.get("GTM_PG_DSN", "postgresql://gtm:gtm@localhost:55432/gtm"))
    p.add_argument("--lakehouse", default=str(ROOT / "lakehouse"))
    p.add_argument("--out", default=str(ROOT / "results" / "merge_check.json"))
    a = p.parse_args()
    report = {}
    with psycopg.connect(a.dsn) as conn:
        for t, spec in SCHEMA.items():
            cols = [c for c, _ in spec["columns"]]
            src = conn.execute(f"SELECT {', '.join(cols)} FROM {t}").fetchall()
            df = DeltaTable(f"{a.lakehouse}/silver/{t}").to_pandas(columns=cols)
            silver = [tuple(None if (isinstance(v, float) and v != v) else
                            (v.to_pydatetime() if hasattr(v, "to_pydatetime") else v) for v in row)
                      for row in df.itertuples(index=False)]
            report[t] = {"postgres_rows": len(src), "silver_rows": len(silver),
                         "postgres_checksum": hex(checksum(src)), "silver_checksum": hex(checksum(silver))}
            report[t]["match"] = (report[t]["postgres_rows"] == report[t]["silver_rows"]
                                  and report[t]["postgres_checksum"] == report[t]["silver_checksum"])
    report["all_match"] = all(v["match"] for v in report.values())
    print(json.dumps(report, indent=2))
    pathlib.Path(a.out).write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
