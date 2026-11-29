# cdc-lakehouse

A small, complete data platform for go-to-market (GTM) data: sales pipeline, accounts, contacts and support tickets.

Changes in a Postgres CRM database flow into a Delta Lake lakehouse in near real time (CDC + Spark Structured Streaming in Scala). A nightly-style batch job (ELT) rebuilds the same metrics from a full snapshot, and a check proves both paths agree. The metrics are served over gRPC and REST. An AI layer adds natural-language-to-SQL, RAG search over support text, and an MCP server so Claude (or Copilot) can use the data as tools.

It runs on one laptop with Docker and a JDK.

## What it shows

| Area | Where |
|---|---|
| Change data capture (Debezium, Postgres WAL, Kafka) | `docker-compose.yml`, `connect/` |
| Streaming, near real time (Spark Structured Streaming, Scala) | `streaming/src/main/scala/gtm/` |
| Lakehouse: Delta Lake, medallion bronze / silver / gold | `StreamingJob.scala`, `sql/gold/` |
| MERGE with upserts + deletes, dedup by LSN, idempotent replays | `Cdc.scala` |
| Hive metastore (Postgres backed) + a Hive Parquet table | `conf/spark-lakehouse.conf`, `batch/elt_batch.py` |
| Batch ELT (load raw first, transform with SQL in the lakehouse) | `batch/elt_batch.py` |
| Batch vs stream reconciliation | `batch/reconcile.py`, `bench/merge_check.py` |
| gRPC (protobuf contract) and REST APIs | `serving/` |
| NL-to-SQL with schema retrieval, read-only guard, self-correction | `ai/gtm_ai/nl2sql.py`, `sqlengine.py` |
| RAG: BM25 + vector (pgvector) hybrid, answers with citations | `ai/gtm_ai/rag.py` |
| MCP server + Claude skill | `ai/gtm_ai/mcp_server.py`, `ai/claude-skill/` |
| Orchestration | `Makefile`, `orchestration/airflow/` |

## Architecture

```mermaid
flowchart LR
  subgraph Source
    PG[(Postgres<br/>accounts, contacts,<br/>opportunities, tickets)]
    GEN[generator<br/>seed + live traffic] --> PG
  end
  PG -- WAL / pgoutput --> DBZ[Debezium<br/>Kafka Connect]
  DBZ --> K[(Kafka<br/>gtm.public.*)]
  K --> SS[Spark Structured Streaming<br/>Scala, foreachBatch]
  subgraph Lakehouse [Delta Lake + Hive metastore]
    B[bronze.cdc_events<br/>raw JSON, append]
    S[silver.*<br/>MERGE upsert/delete]
    G[gold.*<br/>pipeline, SLA, health]
    R[raw.* snapshot] --> GB[gold_batch.*]
  end
  SS --> B --> S --> G
  PG -- JDBC snapshot --> BATCH[PySpark ELT batch] --> R
  G <-. reconcile .-> GB
  G --> API[gRPC :50051<br/>REST :18000]
  G --> AI[NL-to-SQL, RAG, MCP tools]
  S --> AI
```

Plain reading: every row change in Postgres becomes one Kafka message. Each micro-batch (1 s trigger) writes the raw messages to bronze, applies the newest change per key to silver with `MERGE`, then rebuilds gold with SQL. The batch job reads Postgres directly and runs the same gold SQL files, so if CDC loses or misorders anything, the two gold layers will differ.

## Data model

Four source tables in `schema/001_gtm_schema.sql` (machine-readable copy: `schema/tables.json`). The generator in `generator/` makes synthetic data with Faker. Size is one setting: `GTM_SCALE` (default 1 = 200 accounts, 800 contacts, 2,000 opportunities, 5,000 tickets).

Gold tables (SQL in `sql/gold/`):

| Table | Grain | Main columns |
|---|---|---|
| `gold.pipeline_daily` | close day x stage | opportunity_count, total_amount, weighted_amount |
| `gold.ticket_sla` | product | open_backlog, sla_breached, breach_rate_pct, avg_resolution_hours |
| `gold.account_health` | account | health_score 0-100, health_band, and its inputs |

Health score = pipeline (30) + smoothed win rate (30) + support load (40). The formula is at the top of `sql/gold/account_health.sql`.

## How to run

Needs: Docker with Compose, Java 17 or 21, [uv](https://docs.astral.sh/uv/). sbt is downloaded from Maven Central into `.tools/` by `scripts/sbt`.

```bash
uv sync                      # Python deps (PySpark, delta-rs, gRPC, FastAPI, ...)
make up                      # Postgres, metastore DB, Kafka, Debezium
make seed connector          # synthetic data + start CDC
make stream-bg               # build the Scala job and start streaming
make traffic RATE=50 DURATION=90   # live inserts / updates / deletes
make latency merge-check     # CDC latency + silver == Postgres check
make batch reconcile         # ELT batch + stream vs batch check
make api                     # gRPC on 50051, REST on 18000
uv run python -m gtm_api.client_example
make down                    # stop and remove containers + volumes
```

Or `make demo` for the whole flow. `make help` lists every target.

Tests:

```bash
make test-py      # pytest: API (gRPC + REST) and AI layer with a mock LLM
make test-scala   # ScalaTest: CDC parsing, dedup, MERGE rules, gold SQL
```

REST examples:

```bash
curl localhost:18000/v1/accounts/42/health
curl 'localhost:18000/v1/pipeline?stage=negotiation&from_date=2026-12-01'
curl 'localhost:18000/v1/tickets/sla?product=Ads'
```

## AI layer

```bash
uv sync --extra ai           # sentence-transformers (all-MiniLM-L6-v2) + MCP SDK
```

The LLM is any OpenAI-compatible endpoint. Default is a local Ollama model:

| Env var | Default |
|---|---|
| `GTM_LLM_BASE_URL` | `http://localhost:11434/v1` |
| `GTM_LLM_MODEL` | `qwen2.5:3b-instruct` |
| `GTM_LLM_API_KEY` | not set (read from env only, never logged) |
| `GTM_PG_DSN` | not set = in-memory vectors; set it to use pgvector in Postgres |

```bash
uv run python -m gtm_ai ask "Which product has the highest SLA breach rate?"
uv run python -m gtm_ai search "SSO login keeps looping"
uv run python -m gtm_ai answer "How fast must we reply to an urgent ticket?"
make ai-eval ai-bench
```

The same three tools (`run_sql`, `search_tickets`, `account_health`) are on REST under `/v1/tools/*` when the API starts with `GTM_WITH_AI=1`.

### Connect to Claude Code or Claude Desktop

Claude Code:

```bash
claude mcp add gtm-lakehouse -e PYTHONPATH=ai:serving \
  -e GTM_LAKEHOUSE=/path/to/cdc-lakehouse/lakehouse \
  -- uv --directory /path/to/cdc-lakehouse run python -m gtm_ai.mcp_server
```

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "gtm-lakehouse": {
      "command": "uv",
      "args": ["--directory", "/path/to/cdc-lakehouse", "run", "python", "-m", "gtm_ai.mcp_server"],
      "env": {"PYTHONPATH": "ai:serving", "GTM_LAKEHOUSE": "/path/to/cdc-lakehouse/lakehouse"}
    }
  }
}
```

Copy `ai/claude-skill/` into `~/.claude/skills/gtm-lakehouse-analyst/` to give Claude the usage rules and prompts.

## Results

**Status: not yet measured.** There are no real numbers in this repo until the commands below are run. Each command writes a JSON file in `results/`.

Plan: small demo data (`GTM_SCALE=1`), Spark `local[4]` with 2 GB driver memory, one short run per measurement. Write down CPU, RAM and OS next to the numbers. On a shared machine, say the runs are noisy.

```bash
uv sync && make up seed connector stream-bg
```

| What | Command | Output | Method |
|---|---|---|---|
| CDC latency + throughput | `make traffic RATE=50 DURATION=90 && sleep 30 && make latency RATE=50` (repeat with `RATE=200`) | `cdc_latency.json` | Per event: time its micro-batch finished the silver MERGE (and gold refresh) minus Postgres commit time (`source.ts_ms`). Snapshot events skipped. Use `--since-ms` in `bench/cdc_latency.py` to separate runs. |
| MERGE correctness | `make merge-check` | `merge_check.json` | Per table: row count + order-independent md5 checksum, Postgres vs silver, after inserts, updates, deletes, cascades. |
| Batch vs stream | `make stream-stop batch reconcile` | `reconciliation.json` | `EXCEPT ALL` both ways: silver vs raw snapshot, gold vs gold_batch. |
| gRPC vs REST | `make api` (other terminal), then `make api-bench` | `api_latency.json` | 1,000 sequential `GetAccountHealth` calls each after 100 warm-up, warm connections, same `GoldStore`. |
| RAG retrieval | `uv sync --extra ai && uv run python ai/eval/run_rag_eval.py` | `ai_rag_eval.json` | 20 labelled questions, 50 docs. recall@5 and MRR for vector, BM25, hybrid (RRF). |
| NL-to-SQL | run Ollama with `qwen2.5:3b-instruct` (or set `GTM_LLM_*`), then `uv run python ai/eval/run_nl2sql_eval.py` | `ai_nl2sql_eval.json` | 20 questions with gold SQL. Correct = same result rows. With and without self-correction. |
| AI tool latency | `make ai-bench` | `ai_tool_latency.json` | 200 calls per tool, in-process. p50 / p95. |

Then `make down`.

| Metric | Value |
|---|---|
| CDC latency to silver, p50 / p95 | not yet measured |
| CDC latency to gold, p50 / p95 | not yet measured |
| Streaming throughput (events/s) | not yet measured |
| Silver == Postgres (rows + checksum) | not yet measured |
| Stream gold == batch gold | not yet measured |
| gRPC vs REST p50 / p95 | not yet measured |
| NL-to-SQL execution accuracy (with / without self-correction) | not yet measured |
| RAG recall@5 and MRR (vector vs hybrid) | not yet measured |
| AI tool latency p50 / p95 | not yet measured |

## Layout

```
schema/         source DDL + tables.json contract
generator/      synthetic data: seed + live traffic
connect/        Debezium connector config
streaming/      Scala sbt project (job + ScalaTest)
sql/gold/       gold SQL, shared by stream and batch
batch/          PySpark ELT batch + reconciliation
serving/        proto, gRPC + REST server, client, tests
ai/             NL-to-SQL, RAG, MCP server, eval sets, Claude skill, tests
bench/          latency, MERGE check, API benchmark
orchestration/  Airflow DAG for the nightly batch
results/        measured numbers (JSON, after a run)
```

Design choices and the Azure mapping are in [DESIGN.md](DESIGN.md).
