"""Read gold Delta tables with delta-rs (no JVM). Cached per table version."""
from __future__ import annotations

import datetime as dt
import decimal
import os
import pathlib
import threading
import time

import pandas as pd
from deltalake import DeltaTable

DEFAULT_LAKEHOUSE = pathlib.Path(os.environ.get(
    "GTM_LAKEHOUSE", pathlib.Path(__file__).resolve().parents[2] / "lakehouse"))


def _plain(v):
    """Make a pandas cell JSON / protobuf friendly."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, (dt.date, dt.datetime, pd.Timestamp)):
        return v.isoformat()
    if hasattr(v, "item"):  # numpy scalar
        return v.item()
    return v


class GoldStore:
    """Loads gold.<table> from <lakehouse>/gold/<table>. Re-checks the Delta version at most every `ttl` s."""

    def __init__(self, lakehouse: str | pathlib.Path = DEFAULT_LAKEHOUSE, ttl: float = 1.0):
        self.root = pathlib.Path(lakehouse)
        self.ttl = ttl
        self._cache: dict[str, tuple[int, float, pd.DataFrame]] = {}
        self._lock = threading.Lock()

    def table(self, name: str) -> tuple[pd.DataFrame, int]:
        now = time.monotonic()
        with self._lock:
            hit = self._cache.get(name)
            if hit and now - hit[1] < self.ttl:
                return hit[2], hit[0]
            dtab = DeltaTable(str(self.root / "gold" / name))
            version = dtab.version()
            if hit and hit[0] == version:
                self._cache[name] = (version, now, hit[2])
                return hit[2], version
            df = dtab.to_pandas()
            self._cache[name] = (version, now, df)
            return df, version

    @staticmethod
    def _records(df: pd.DataFrame) -> list[dict]:
        return [{k: _plain(v) for k, v in row.items()} for row in df.to_dict(orient="records")]

    def account_health(self, account_id: int) -> dict | None:
        df, _ = self.table("account_health")
        hit = df[df["account_id"] == account_id]
        return self._records(hit)[0] if len(hit) else None

    def pipeline(self, stage: str | None = None, from_date: str | None = None,
                 to_date: str | None = None) -> tuple[list[dict], int]:
        df, v = self.table("pipeline_daily")
        days = pd.to_datetime(df["close_date"]).dt.date
        mask = pd.Series(True, index=df.index)
        if stage:
            mask &= df["stage"] == stage
        if from_date:
            mask &= days >= dt.date.fromisoformat(from_date)
        if to_date:
            mask &= days <= dt.date.fromisoformat(to_date)
        out = df[mask].sort_values(["close_date", "stage"])
        return self._records(out), v

    def ticket_sla(self, product: str | None = None) -> tuple[list[dict], int]:
        df, v = self.table("ticket_sla")
        if product:
            df = df[df["product"] == product]
        return self._records(df.sort_values("product")), v
