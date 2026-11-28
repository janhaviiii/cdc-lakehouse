"""CLI: python -m gtm_generator {schema,seed,live}"""
from __future__ import annotations

import argparse
import json
import os
import pathlib

import psycopg

from . import live, seed

DEFAULT_DSN = os.environ.get("GTM_PG_DSN", "postgresql://gtm:gtm@localhost:55432/gtm")
SCHEMA = pathlib.Path(__file__).resolve().parents[2] / "schema" / "001_gtm_schema.sql"


def main() -> None:
    p = argparse.ArgumentParser(prog="gtm_generator")
    p.add_argument("--dsn", default=DEFAULT_DSN)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("schema", help="apply schema/001_gtm_schema.sql")
    s = sub.add_parser("seed", help="bulk load a starting dataset")
    s.add_argument("--scale", type=float, default=float(os.environ.get("GTM_SCALE", "1")))
    s.add_argument("--seed", type=int, default=7)
    lv = sub.add_parser("live", help="insert/update/delete at a fixed rate")
    lv.add_argument("--rate", type=float, default=50, help="operations per second")
    lv.add_argument("--duration", type=float, default=60, help="seconds")
    lv.add_argument("--seed", type=int, default=11)
    lv.add_argument("--out", help="write stats JSON here")
    a = p.parse_args()

    if a.cmd == "schema":
        with psycopg.connect(a.dsn, autocommit=True) as conn:
            conn.execute(SCHEMA.read_text())
        print(f"applied {SCHEMA.name}")
    elif a.cmd == "seed":
        print(json.dumps(seed.seed(a.dsn, a.scale, a.seed)))
    elif a.cmd == "live":
        stats = live.run(a.dsn, a.rate, a.duration, a.seed)
        print(json.dumps(stats))
        if a.out:
            pathlib.Path(a.out).write_text(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
