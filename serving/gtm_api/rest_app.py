"""REST (FastAPI) view of the same gold data, plus the AI tools when the ai/ package is present."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException

from .store import GoldStore


def create_app(store: GoldStore, ai_tools=None) -> FastAPI:
    app = FastAPI(title="GTM gold API", version="0.1.0")

    @app.get("/healthz")
    def healthz():
        return {"ok": True}

    @app.get("/v1/accounts/{account_id}/health")
    def account_health(account_id: int):
        row = store.account_health(account_id)
        if row is None:
            raise HTTPException(404, f"account {account_id} not found")
        return row

    @app.get("/v1/pipeline")
    def pipeline(stage: str | None = None, from_date: str | None = None, to_date: str | None = None):
        rows, v = store.pipeline(stage, from_date, to_date)
        return {"rows": rows, "table_version": v}

    @app.get("/v1/tickets/sla")
    def ticket_sla(product: str | None = None):
        rows, v = store.ticket_sla(product)
        return {"rows": rows, "table_version": v}

    if ai_tools is not None:
        # Same three tools the MCP server exposes (see ai/gtm_ai/tools.py).
        @app.post("/v1/tools/run_sql")
        def run_sql(body: dict):
            return ai_tools.run_sql(body.get("sql", ""), body.get("question"))

        @app.post("/v1/tools/search_tickets")
        def search_tickets(body: dict):
            return ai_tools.search_tickets(body["query"], int(body.get("k", 5)))

        @app.get("/v1/tools/account_health/{account_id}")
        def tool_account_health(account_id: int):
            return ai_tools.account_health(account_id)

    return app
