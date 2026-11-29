# Design notes

Short notes on each choice, what it costs, and what I would do at larger scale.

## 1. Source and CDC

- **Postgres + Debezium (pgoutput) + Kafka.** Debezium reads the write-ahead log through a logical replication slot. The app does not change, there are no triggers or polling queries, and deletes are captured (a polling `updated_at` query cannot see deletes).
- **Image versions.** `debezium/connect:3.0.0.Final` is the last Debezium image on Docker Hub (newer ones are on quay.io). `apache/kafka:3.9.1` runs in KRaft mode, so there is no ZooKeeper.
- **pgvector image as the source DB.** `pgvector/pgvector:0.8.6-pg17` is plain Postgres 17 plus the vector extension. The AI layer can keep embeddings next to the CRM data without a second database.
- **Converter settings.** JSON without embedded schemas (smaller messages), `decimal.handling.mode=string` (exact money values), `tombstones.on.delete=false` (a delete is one event).
- **Replica identity is the default (primary key).** Delete events carry only the key in `before`. That is all MERGE needs.
- **Cascades.** Deleting an account cascades in Postgres. Logical decoding emits a delete for every child row, so silver stays correct with no extra logic.

Fallback if Debezium is too heavy: Postgres logical replication read directly with `pgoutput` or `wal2json` from a small Python consumer. Not needed here, kept as an option.

## 2. Streaming job (Scala)

- **One query, `foreachBatch`.** Each micro-batch does bronze append, then silver MERGE, then gold refresh. Fewer hops than three chained streams, so lower latency, and one checkpoint to reason about.
- **Bronze** is one table `bronze.cdc_events`, partitioned by source table, with the raw JSON. Silver can be rebuilt from bronze at any time.
- **Exactly-once into bronze:** the append uses Delta's idempotent write options `txnAppId` + `txnVersion = batchId`. If Spark replays a batch after a crash, Delta skips the duplicate commit.
- **Silver MERGE rules** (`Cdc.mergeInto`):
  1. Dedup inside the batch: newest change per key by `source.lsn`, then Kafka offset.
  2. Apply only if `s._src_lsn >= t._src_lsn`. An old event never overwrites new data. A replayed batch is a no-op.
  3. Delete when the newest event is `d`. A delete for an unknown key does nothing.
- **Change Data Feed is on for silver.** Downstream jobs can read only the changed rows later.
- **Gold is a full recompute from silver each batch.** At this data size it is cheap and always exact. At larger scale I would make gold incremental from the silver change feed, or refresh it on a slower trigger (`--gold-every-ms` already exists).
- **Spark 4.0.1, Delta 4.0.1, Scala 2.13, Java 17/21.** Spark 4 needs Scala 2.13. Java 27 on this machine is too new for Spark, so `scripts/find-java.sh` picks a 17 or 21 JDK.

## 3. Hive metastore

- Spark's built-in Hive client with a **Postgres-backed metastore** (`metastore-db` container). Embedded Derby allows only one process at a time, and the stream, the batch job and ad-hoc SQL all need the catalog together.
- Databases `bronze`, `silver`, `gold`, `raw`, `gold_batch`, `gold_hive` are registered there, so `spark.sql("SELECT * FROM gold.account_health")` works from any Spark job.
- Delta tables are stored in the metastore in Spark's own format (Hive itself cannot read Delta). To show a classic Hive table too, the batch job writes `gold_hive.pipeline_daily_snapshot` as `STORED AS PARQUET` and `PARTITIONED BY (snapshot_date)`.
- Trade-off: no standalone Hive Metastore service (Thrift). One less container. At scale use a shared HMS or Unity Catalog.

## 4. Batch path (ELT) and reconciliation

- **E+L:** JDBC snapshot of all four tables into `raw.*` Delta tables, no changes.
- **T:** the same `sql/gold/*.sql` files run inside the lakehouse into `gold_batch.*`. One definition of each metric, two engines feeding it.
- **Why the same SQL:** the check then tests the data path (CDC, ordering, MERGE), not two copies of business logic that could drift.
- **Data time, not wall time.** SLA breach uses `as_of = max(updated_at)` from the data. Batch and stream give the same answer no matter when each one ran.
- **Checks:** `EXCEPT ALL` both ways for silver vs raw and gold vs gold_batch (`batch/reconcile.py`), and row count + order-independent checksum for silver vs Postgres (`bench/merge_check.py`).

## 5. Serving

- **One process, two protocols.** gRPC (`serving/proto/gtm_gold.proto`) for service-to-service calls and REST (FastAPI) for tools and browsers. Both use the same `GoldStore`, so the latency comparison is fair.
- `GoldStore` reads gold with **delta-rs** (no JVM). It caches each table and reloads only when the Delta version changes. Reads always see a committed snapshot.
- Money is a `double` in the API. Fine for dashboards. A billing API should use a decimal string.

## 6. AI layer

- **NL-to-SQL** (`ai/gtm_ai/nl2sql.py`): BM25 picks the 3 most relevant tables from short "table cards". Only those go into the prompt. The SQL passes a guard (one SELECT/WITH, no write or admin keywords) and runs on a `query_only` connection. On any error the message goes back to the model for a fix, up to 3 tries. The eval reports accuracy with and without that loop.
- **SQL engine for the AI layer:** gold and silver Delta tables are loaded with delta-rs into in-memory SQLite, with schemas named `gold` and `silver`, so table names match the metastore. Starts in about a second, needs no JVM, and is safe to hand to an LLM. Trade-off: SQLite dialect, and data size must fit in memory. At scale, point the same agent at Databricks SQL or Spark Thrift with a read-only user.
- **RAG** (`rag.py`): BM25 and vector search fused with Reciprocal Rank Fusion. BM25 catches exact product words and error codes; vectors catch paraphrases. Embeddings: `all-MiniLM-L6-v2` (384 dims, CPU). Vector store: pgvector in the source Postgres with an HNSW index; an in-memory NumPy store is used when no DSN is set. Answers must cite doc ids; unknown ids are dropped.
- **Corpus:** 50 synthetic docs (20 help-center articles, 20 resolution notes, 10 policies) plus live ticket text from silver. 20 labelled questions are worded differently from the titles on purpose.
- **LLM:** any OpenAI-compatible endpoint. Default is a local Ollama model, so no data leaves the laptop. The key, if any, is read from the environment only.
- **MCP:** `run_sql`, `search_tickets`, `account_health` plus an `account_brief` prompt. The same `GtmTools` class backs the REST `/v1/tools/*` routes, so there is one implementation.

## 7. Mapping to Azure

| Here | Azure |
|---|---|
| Postgres | Azure Database for PostgreSQL (logical replication on) |
| Debezium on Kafka Connect | Debezium on Kafka Connect against Event Hubs, or Azure Data Factory / Fabric mirroring CDC |
| Kafka | Azure Event Hubs (Kafka protocol endpoint, same client code) |
| Spark Structured Streaming (Scala) | Azure Databricks job (same jar), or Synapse Spark |
| Delta Lake on local disk | Delta Lake on ADLS Gen2 (`abfss://`) |
| Hive metastore on Postgres | Unity Catalog (or Hive metastore on Azure SQL) |
| PySpark ELT batch + Makefile / Airflow | Azure Data Factory pipeline calling a Databricks notebook or job |
| gRPC / REST service | Azure Container Apps or AKS, behind API Management |
| Ollama LLM | Azure OpenAI (set `GTM_LLM_BASE_URL` and `GTM_LLM_MODEL`) |
| pgvector + BM25 hybrid | Azure AI Search (hybrid search with semantic ranker), or pgvector on Azure Postgres |
| MCP server | Same server, deployed as a container; tools used from Copilot Studio or Claude |

## 8. What is not done

- Schema evolution in the stream (a new source column needs a code change today).
- Auth on the APIs and the MCP server.
- Gold is recomputed in full each batch (fine at demo size).
- Not yet run end to end. The README "Results" section lists the exact commands to measure.
