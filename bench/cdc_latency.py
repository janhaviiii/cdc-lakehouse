"""End-to-end CDC latency and throughput from what the pipeline itself recorded.

latency(event) = time the micro-batch holding the event finished its silver MERGE (or gold refresh)
                 minus the Postgres commit time of the event (Debezium source.ts_ms).
Both clocks are on the same host. Snapshot events (op = 'r') are skipped.
Throughput = events processed / busy time, per run window.
"""
from __future__ import annotations

import argparse
import json
import pathlib

import pandas as pd
from deltalake import DeltaTable

ROOT = pathlib.Path(__file__).resolve().parents[1]


def pct(s: pd.Series, p: float) -> float:
    return round(float(s.quantile(p)), 1)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--lakehouse", default=str(ROOT / "lakehouse"))
    p.add_argument("--since-ms", type=int, default=0, help="only events committed after this epoch ms")
    p.add_argument("--label", default="run")
    p.add_argument("--out", default=str(ROOT / "results" / "cdc_latency.json"))
    a = p.parse_args()
    lh = pathlib.Path(a.lakehouse)
    batches = pd.read_json(lh / "_metrics" / "stream_batches.jsonl", lines=True)
    ev = DeltaTable(str(lh / "bronze" / "cdc_events")).to_pandas(columns=["batch_id", "op", "src_ts_ms"])
    ev = ev[(ev.op != "r") & (ev.src_ts_ms >= a.since_ms)].merge(batches, on="batch_id")
    ev["to_silver_ms"] = ev.t_silver - ev.src_ts_ms
    ev["to_gold_ms"] = ev.t_gold - ev.src_ts_ms
    b = batches[batches.batch_id.isin(ev.batch_id.unique())]
    busy_s = (b.t_gold.fillna(b.t_silver) - b.t_start).sum() / 1000
    wall_s = (b.t_silver.max() - ev.src_ts_ms.min()) / 1000
    out = {
        "label": a.label, "events": int(len(ev)), "batches": int(len(b)),
        "silver_latency_ms": {"p50": pct(ev.to_silver_ms, .5), "p95": pct(ev.to_silver_ms, .95)},
        "gold_latency_ms": {"p50": pct(ev.to_gold_ms.dropna(), .5), "p95": pct(ev.to_gold_ms.dropna(), .95)},
        "throughput_events_per_s_wall": round(len(ev) / wall_s, 1) if wall_s > 0 else None,
        "throughput_events_per_s_busy": round(len(ev) / busy_s, 1) if busy_s > 0 else None,
        "mean_batch_ms": round(float((b.t_gold.fillna(b.t_silver) - b.t_start).mean()), 1),
    }
    print(json.dumps(out, indent=2))
    path = pathlib.Path(a.out)
    runs = json.loads(path.read_text()) if path.exists() else []
    path.write_text(json.dumps(runs + [out], indent=2))


if __name__ == "__main__":
    main()
