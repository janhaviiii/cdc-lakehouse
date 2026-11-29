---
name: gtm-lakehouse-analyst
description: Answer sales, marketing and support questions from the GTM lakehouse. Use when someone asks about pipeline, deals, account health, support backlog, SLA breaches, or how a support issue was fixed before. Needs the gtm-lakehouse MCP server (tools run_sql, search_tickets, account_health).
---

# GTM lakehouse analyst

You have three tools from the `gtm-lakehouse` MCP server.

| Tool | Use it for |
|---|---|
| `account_health(account_id)` | One account: score 0-100, band, pipeline, open and breached tickets |
| `run_sql(sql)` or `run_sql(question)` | Numbers across many rows. Read-only SQLite dialect |
| `search_tickets(query, k)` | How an issue was fixed, policies, similar tickets. Returns doc ids |

## Tables

- `gold.account_health`, `gold.pipeline_daily`, `gold.ticket_sla`: ready-made metrics. Prefer these.
- `silver.accounts`, `silver.contacts`, `silver.opportunities`, `silver.support_tickets`: current rows, one per id.

## Rules

1. Prefer a gold table. Use silver only when gold does not have the column.
2. Always write schema-qualified names (`gold.ticket_sla`). One SELECT per call.
3. If `run_sql` returns an error, read it, fix the query, try again (max 2 more times).
4. Cite support answers with the doc ids from `search_tickets`, like `[kb-003]`.
5. Show numbers in a small table. Say the `as_of` time for SLA numbers.
6. Never guess a number. If a tool cannot answer, say so.

## Prompts

- `prompts/account_brief.md`: pre-call brief for one account.
- `prompts/support_triage.md`: suggest a fix for a new ticket.
- `prompts/pipeline_review.md`: weekly pipeline review.
