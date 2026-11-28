# One-command flows. Run `make help` for the list.
SHELL := /bin/bash
ROOT := $(shell pwd)
export JAVA_HOME ?= $(shell scripts/find-java.sh)
export PYSPARK_PYTHON := $(ROOT)/.venv/bin/python
export PYTHONPATH := $(ROOT)/generator:$(ROOT)/serving:$(ROOT)/ai:$(ROOT)
LAKEHOUSE ?= $(ROOT)/lakehouse
RATE ?= 50
DURATION ?= 90
GTM_SCALE ?= 1
export GTM_SCALE
PY := uv run python
JAR := streaming/target/scala-2.13/gtm-streaming_2.13-0.1.0.jar
SPARK_SUBMIT := uv run spark-submit --properties-file conf/spark-lakehouse.conf \
	--conf spark.sql.warehouse.dir=$(LAKEHOUSE)/warehouse --conf spark.jars.ivy=$(ROOT)/.tools/ivy

.PHONY: help up seed connector build test test-scala test-py stream stream-bg stream-stop traffic batch \
        reconcile merge-check latency proto api api-bench ai-eval ai-bench mcp demo down

help:
	@grep -E '^[a-z-]+:.*## ' Makefile | sed 's/:.*## /\t/'

up: ## start Postgres, metastore DB, Kafka, Debezium Connect
	docker compose up -d --wait

seed: ## create a small synthetic GTM dataset (GTM_SCALE=10 for 10x)
	$(PY) -m gtm_generator seed

connector: ## register the Debezium Postgres connector
	connect/register.sh

build: ## compile the Scala streaming job (sbt is downloaded into .tools/)
	cd streaming && ../scripts/sbt package

test-scala: ## ScalaTest: CDC parsing, dedup, MERGE rules, gold SQL
	cd streaming && ../scripts/sbt test

test-py: ## pytest: API (gRPC + REST) and AI layer with a mock LLM
	uv run pytest -q

test: test-scala test-py

stream: build ## run the streaming job in the foreground
	$(SPARK_SUBMIT) --class gtm.StreamingJob $(JAR) --lakehouse $(LAKEHOUSE)

stream-bg: build ## run the streaming job in the background (log in lakehouse/_logs)
	mkdir -p $(LAKEHOUSE)/_logs
	nohup $(SPARK_SUBMIT) --class gtm.StreamingJob $(JAR) --lakehouse $(LAKEHOUSE) \
		> $(LAKEHOUSE)/_logs/stream.log 2>&1 & echo $$! > $(LAKEHOUSE)/_logs/stream.pid

stream-stop: ## stop the background streaming job
	-kill $$(cat $(LAKEHOUSE)/_logs/stream.pid) 2>/dev/null

traffic: ## live inserts/updates/deletes: make traffic RATE=200 DURATION=90
	mkdir -p results
	$(PY) -m gtm_generator live --rate $(RATE) --duration $(DURATION) --out results/traffic_$(RATE).json

batch: ## ELT batch: Postgres snapshot -> raw.* -> gold_batch.* (+ a Hive Parquet table)
	$(SPARK_SUBMIT) batch/elt_batch.py --lakehouse $(LAKEHOUSE)

reconcile: ## stream gold == batch gold, silver == snapshot
	$(SPARK_SUBMIT) batch/reconcile.py

merge-check: ## silver == Postgres (row counts + checksums)
	$(PY) bench/merge_check.py --lakehouse $(LAKEHOUSE)

latency: ## CDC latency p50/p95 and throughput from pipeline metrics
	$(PY) bench/cdc_latency.py --lakehouse $(LAKEHOUSE) --label rate_$(RATE)

proto: ## regenerate Python gRPC stubs
	cd serving && uv run python -m grpc_tools.protoc -I proto --python_out=gtm_api/gen \
		--pyi_out=gtm_api/gen --grpc_python_out=gtm_api/gen proto/gtm_gold.proto
	sed -i 's/^import gtm_gold_pb2 as/from . import gtm_gold_pb2 as/' serving/gtm_api/gen/gtm_gold_pb2_grpc.py

api: ## gRPC :50051 + REST :18000 (add GTM_WITH_AI=1 for /v1/tools/*)
	GTM_LAKEHOUSE=$(LAKEHOUSE) $(PY) -m gtm_api.server

api-bench: ## gRPC vs REST latency (api must be running)
	$(PY) bench/api_bench.py

ai-eval: ## RAG recall@5 / MRR + NL-to-SQL accuracy (needs `uv sync --extra ai` and an LLM)
	GTM_LAKEHOUSE=$(LAKEHOUSE) $(PY) ai/eval/run_rag_eval.py
	GTM_LAKEHOUSE=$(LAKEHOUSE) $(PY) ai/eval/run_nl2sql_eval.py

ai-bench: ## latency p50/p95 per AI tool
	GTM_LAKEHOUSE=$(LAKEHOUSE) $(PY) ai/eval/bench_tools.py

mcp: ## MCP server on stdio (for Claude Code / Claude Desktop)
	GTM_LAKEHOUSE=$(LAKEHOUSE) $(PY) -m gtm_ai.mcp_server

demo: up seed connector stream-bg ## full flow: stack, data, CDC, stream, traffic, checks, batch
	sleep 60   # stream starts and processes the Debezium snapshot
	$(MAKE) traffic RATE=$(RATE) DURATION=$(DURATION)
	sleep 30   # let the stream catch up
	$(MAKE) latency merge-check stream-stop batch reconcile

down: ## stop containers and remove their volumes
	docker compose down -v
