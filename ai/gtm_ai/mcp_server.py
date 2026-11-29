"""MCP server (stdio) exposing run_sql, search_tickets and account_health to Claude Code,
Claude Desktop, Copilot or any MCP client. Needs the optional `mcp` package (`uv sync --extra ai`).

Run:  GTM_LAKEHOUSE=./lakehouse uv run python -m gtm_ai.mcp_server
"""
from __future__ import annotations

import os
import pathlib

from mcp.server.fastmcp import FastMCP

from .tools import GtmTools

LAKEHOUSE = os.environ.get("GTM_LAKEHOUSE", str(pathlib.Path(__file__).resolve().parents[2] / "lakehouse"))
mcp = FastMCP("gtm-lakehouse")
_tools: GtmTools | None = None


def tools() -> GtmTools:
    global _tools
    if _tools is None:
        _tools = GtmTools.from_env(LAKEHOUSE)
    return _tools


@mcp.tool()
def run_sql(sql: str = "", question: str = "") -> dict:
    """Read-only SQL over the GTM lakehouse (SQLite dialect). Tables: gold.account_health,
    gold.pipeline_daily, gold.ticket_sla, silver.accounts, silver.contacts, silver.opportunities,
    silver.support_tickets. Pass `sql`, or pass `question` in plain English to use NL-to-SQL."""
    return tools().run_sql(sql, question or None)


@mcp.tool()
def search_tickets(query: str, k: int = 5) -> dict:
    """Search support tickets, resolution notes and help-center articles. Returns doc ids to cite."""
    return tools().search_tickets(query, k)


@mcp.tool()
def account_health(account_id: int) -> dict:
    """Health score (0-100), band and inputs for one account."""
    return tools().account_health(account_id)


@mcp.prompt()
def account_brief(account_id: int) -> str:
    """Prompt: a short pre-call brief for a sales or success rep."""
    return (f"Call account_health for account {account_id}. Then call search_tickets with the products "
            "from its open tickets. Write a 5-line brief: health band and why, open pipeline, top support "
            "risk with doc citations, and one next step.")


if __name__ == "__main__":
    mcp.run()
