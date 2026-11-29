"""Nightly-style batch path (ELT).

E + L: copy a full snapshot of every source table from Postgres into raw.* Delta tables, as-is.
T:     run the same gold SQL files as the streaming job, inside the lakehouse, into gold_batch.*.
Also:  write a classic Hive table (STORED AS PARQUET, partitioned by snapshot_date).

Run with spark-submit (see Makefile target `batch`).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import time

from pyspark.sql import SparkSession

ROOT = pathlib.Path(__file__).resolve().parents[1]
TABLES = json.loads((ROOT / "schema" / "tables.json").read_text())
SOURCE_TABLES = [t for t in TABLES if not t.startswith("_")]
GOLD = ["pipeline_daily", "ticket_sla", "account_health"]


def gold_sql(name: str, src: str) -> str:
    return (ROOT / "sql" / "gold" / f"{name}.sql").read_text().replace("${src}", src)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--lakehouse", default=str(ROOT / "lakehouse"))
    p.add_argument("--jdbc-url", default=os.environ.get("GTM_JDBC_URL", "jdbc:postgresql://localhost:55432/gtm"))
    p.add_argument("--user", default="gtm")
    p.add_argument("--password", default=os.environ.get("GTM_PG_PASSWORD", "gtm"))
    a = p.parse_args()
    root = pathlib.Path(a.lakehouse).resolve()

    spark = SparkSession.builder.appName("gtm-elt-batch").enableHiveSupport().getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    for db in ("raw", "gold_batch", "gold_hive"):
        spark.sql(f"CREATE DATABASE IF NOT EXISTS {db} LOCATION '{root}/{db}'")

    timings = {}
    t0 = time.time()
    # ---- Extract + Load: raw copy, no transformation ----
    for t in SOURCE_TABLES:
        (spark.read.format("jdbc")
         .option("url", a.jdbc_url).option("dbtable", f"public.{t}")
         .option("user", a.user).option("password", a.password)
         .option("fetchsize", 5000).load()
         .write.format("delta").mode("overwrite").option("overwriteSchema", "true")
         .saveAsTable(f"raw.{t}"))
    timings["extract_load_s"] = round(time.time() - t0, 2)

    # ---- Transform: SQL inside the lakehouse ----
    t1 = time.time()
    for g in GOLD:
        spark.sql(f"CREATE OR REPLACE TABLE gold_batch.{g} USING delta AS {gold_sql(g, 'raw')}")
    timings["transform_s"] = round(time.time() - t1, 2)

    # ---- A plain Hive table (Hive SerDe, Parquet), partitioned by snapshot day ----
    snap = dt.date.today().isoformat()
    spark.sql("""
        CREATE TABLE IF NOT EXISTS gold_hive.pipeline_daily_snapshot (
          close_date DATE, stage STRING, opportunity_count BIGINT,
          total_amount DECIMAL(18,2), weighted_amount DECIMAL(18,2))
        PARTITIONED BY (snapshot_date STRING)
        STORED AS PARQUET""")
    spark.sql(f"""
        INSERT OVERWRITE TABLE gold_hive.pipeline_daily_snapshot PARTITION (snapshot_date='{snap}')
        SELECT close_date, stage, opportunity_count, total_amount, weighted_amount
        FROM gold_batch.pipeline_daily""")

    counts = {f"raw.{t}": spark.table(f"raw.{t}").count() for t in SOURCE_TABLES}
    print(json.dumps({"timings": timings, "counts": counts, "hive_partition": snap}))
    spark.stop()


if __name__ == "__main__":
    main()
