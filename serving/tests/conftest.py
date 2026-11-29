import datetime as dt
from decimal import Decimal

import pandas as pd
import pyarrow as pa
import pytest
from deltalake import write_deltalake


def write_gold(root, name, df: pd.DataFrame, schema: pa.Schema | None = None):
    table = pa.Table.from_pandas(df, schema=schema, preserve_index=False)
    write_deltalake(str(root / "gold" / name), table, mode="overwrite")


@pytest.fixture()
def lakehouse(tmp_path):
    """A tiny gold layer written with delta-rs, shaped like the Spark output."""
    write_gold(tmp_path, "account_health", pd.DataFrame([
        dict(account_id=1, name="Acme", segment="SMB", region="NA", contacts=3,
             open_pipeline=Decimal("50000.00"), won_deals=1, lost_deals=1, open_tickets=1,
             open_breached_tickets=0, health_score=Decimal("62.0"), health_band="watch"),
        dict(account_id=2, name="Globex", segment="Enterprise", region="EMEA", contacts=9,
             open_pipeline=Decimal("250000.00"), won_deals=5, lost_deals=0, open_tickets=0,
             open_breached_tickets=0, health_score=Decimal("95.7"), health_band="healthy"),
    ]), pa.schema([("account_id", pa.int64()), ("name", pa.string()), ("segment", pa.string()),
                   ("region", pa.string()), ("contacts", pa.int64()),
                   ("open_pipeline", pa.decimal128(18, 2)), ("won_deals", pa.int64()),
                   ("lost_deals", pa.int64()), ("open_tickets", pa.int64()),
                   ("open_breached_tickets", pa.int64()), ("health_score", pa.decimal128(4, 1)),
                   ("health_band", pa.string())]))
    write_gold(tmp_path, "pipeline_daily", pd.DataFrame([
        dict(close_date=dt.date(2026, 12, 1), stage="proposal", opportunity_count=4,
             total_amount=Decimal("40000.00"), weighted_amount=Decimal("20000.00")),
        dict(close_date=dt.date(2026, 12, 2), stage="negotiation", opportunity_count=2,
             total_amount=Decimal("30000.00"), weighted_amount=Decimal("22500.00")),
    ]), pa.schema([("close_date", pa.date32()), ("stage", pa.string()), ("opportunity_count", pa.int64()),
                   ("total_amount", pa.decimal128(18, 2)), ("weighted_amount", pa.decimal128(18, 2))]))
    write_gold(tmp_path, "ticket_sla", pd.DataFrame([
        dict(product="Ads", total_tickets=10, open_backlog=3, open_high_priority=1, sla_breached=2,
             open_breached=1, breach_rate_pct=20.0, avg_resolution_hours=12.5),
        dict(product="Recruiter", total_tickets=5, open_backlog=0, open_high_priority=0, sla_breached=0,
             open_breached=0, breach_rate_pct=0.0, avg_resolution_hours=3.0),
    ]))
    return tmp_path
