"""Read-only SQL over the lakehouse for the AI layer.

Loads gold.* and silver.* Delta tables (via delta-rs, no JVM) into an in-memory SQLite database
with ATTACHed schemas named `gold` and `silver`, so table names match the Hive metastore names.
The connection is switched to query_only, and every query also passes `guard_sql` first.
"""
from __future__ import annotations

import pathlib
import re
import sqlite3

import pyarrow as pa
import pyarrow.compute as pc

FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|attach|detach|pragma|vacuum|reindex|truncate|"
    r"grant|revoke|merge|copy|call|exec|execute|load_extension)\b", re.I)


class UnsafeSQL(ValueError):
    pass


def guard_sql(sql: str) -> str:
    """Allow exactly one SELECT (or WITH ... SELECT). Raise UnsafeSQL otherwise."""
    s = re.sub(r"--[^\n]*", " ", sql)
    s = re.sub(r"/\*.*?\*/", " ", s, flags=re.S).strip().rstrip(";").strip()
    if not s:
        raise UnsafeSQL("empty query")
    if ";" in s:
        raise UnsafeSQL("only one statement is allowed")
    if not re.match(r"^(select|with)\b", s, re.I):
        raise UnsafeSQL("only SELECT queries are allowed")
    m = FORBIDDEN.search(s)
    if m:
        raise UnsafeSQL(f"keyword not allowed: {m.group(1)}")
    return s


def _to_sqlite_friendly(t: pa.Table) -> pa.Table:
    cols = []
    for f, c in zip(t.schema, t.columns):
        if pa.types.is_decimal(f.type):
            c = pc.cast(c, pa.float64())
        elif pa.types.is_date(f.type) or pa.types.is_timestamp(f.type):
            c = pc.cast(c, pa.string())
        cols.append(c)
    return pa.Table.from_arrays(cols, names=t.column_names)


class LakehouseSQL:
    LAYERS = ("gold", "silver")

    def __init__(self, conn: sqlite3.Connection, max_rows: int = 200):
        self.conn = conn
        self.max_rows = max_rows

    @classmethod
    def from_lakehouse(cls, root: str | pathlib.Path, max_rows: int = 200) -> "LakehouseSQL":
        from deltalake import DeltaTable

        root = pathlib.Path(root)
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        for layer in cls.LAYERS:
            conn.execute(f"ATTACH DATABASE ':memory:' AS {layer}")
            base = root / layer
            if not base.exists():
                continue
            for d in sorted(p for p in base.iterdir() if (p / "_delta_log").exists()):
                cls._load(conn, f"{layer}.{d.name}", DeltaTable(str(d)).to_pyarrow_table())
        conn.execute("PRAGMA query_only = ON")
        return cls(conn, max_rows)

    @classmethod
    def from_tables(cls, tables: dict[str, pa.Table], max_rows: int = 200) -> "LakehouseSQL":
        """Build from in-memory Arrow tables. Keys look like 'gold.account_health'. Used by tests."""
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        for layer in cls.LAYERS:
            conn.execute(f"ATTACH DATABASE ':memory:' AS {layer}")
        for name, t in tables.items():
            cls._load(conn, name, t)
        conn.execute("PRAGMA query_only = ON")
        return cls(conn, max_rows)

    @staticmethod
    def _load(conn: sqlite3.Connection, name: str, t: pa.Table) -> None:
        t = _to_sqlite_friendly(t)
        cols = ", ".join(f'"{c}"' for c in t.column_names)
        conn.execute(f"CREATE TABLE {name} ({cols})")
        rows = list(zip(*[c.to_pylist() for c in t.columns])) if t.num_rows else []
        conn.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * t.num_columns)})", rows)

    def tables(self) -> dict[str, list[str]]:
        out = {}
        for layer in self.LAYERS:
            for (name,) in self.conn.execute(f"SELECT name FROM {layer}.sqlite_master WHERE type='table'"):
                cols = [r[1] for r in self.conn.execute(f"SELECT * FROM pragma_table_info('{name}', '{layer}')")]
                out[f"{layer}.{name}"] = cols
        return out

    def query(self, sql: str) -> dict:
        safe = guard_sql(sql)
        cur = self.conn.execute(f"SELECT * FROM ({safe}) LIMIT {self.max_rows}")
        cols = [d[0] for d in cur.description]
        return {"columns": cols, "rows": [list(r) for r in cur.fetchall()]}
