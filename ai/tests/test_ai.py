import pyarrow as pa
import pytest
from deltalake import write_deltalake
from fastapi.testclient import TestClient

from gtm_ai.corpus import EVAL, help_center_docs
from gtm_ai.llm import MockLLM
from gtm_ai.nl2sql import NL2SQLAgent, SchemaRetriever
from gtm_ai.rag import HashingEmbedder, HybridRetriever, answer, mrr, recall_at_k, rrf
from gtm_ai.sqlengine import LakehouseSQL, UnsafeSQL, guard_sql
from gtm_ai.tools import GtmTools
from gtm_api.rest_app import create_app
from gtm_api.store import GoldStore

HEALTH = pa.table({"account_id": [1, 2, 3], "name": ["Acme", "Globex", "Initech"],
                   "segment": ["SMB", "Enterprise", "Enterprise"],
                   "health_score": [62.0, 95.7, 21.5], "health_band": ["watch", "healthy", "at_risk"]})
SLA = pa.table({"product": ["Ads", "Recruiter"], "open_backlog": [3, 0], "sla_breached": [2, 0],
                "breach_rate_pct": [20.0, 0.0]})


@pytest.fixture()
def engine():
    return LakehouseSQL.from_tables({"gold.account_health": HEALTH, "gold.ticket_sla": SLA})


@pytest.mark.parametrize("bad", [
    "DELETE FROM gold.account_health", "SELECT 1; DROP TABLE gold.ticket_sla",
    "PRAGMA table_info(x)", "WITH x AS (SELECT 1) INSERT INTO y SELECT * FROM x", "",
])
def test_guard_rejects_non_select(bad):
    with pytest.raises(UnsafeSQL):
        guard_sql(bad)


def test_guard_allows_select_and_columns_named_like_keywords():
    assert guard_sql("SELECT updated_at, created_at FROM silver.accounts;") .startswith("SELECT")
    assert guard_sql("-- note\nWITH a AS (SELECT 1 AS n) SELECT n FROM a")


def test_connection_is_query_only_even_without_the_guard(engine):
    with pytest.raises(Exception):
        engine.conn.execute("DELETE FROM gold.account_health")


def test_engine_loads_delta_tables(tmp_path):
    write_deltalake(str(tmp_path / "gold" / "account_health"), HEALTH)
    e = LakehouseSQL.from_lakehouse(tmp_path)
    assert e.query("SELECT COUNT(*) FROM gold.account_health")["rows"] == [[3]]


def test_schema_retrieval_picks_the_right_table(engine):
    r = SchemaRetriever(engine.tables())
    assert r.retrieve("Which product has the worst SLA breach rate?", k=1) == ["gold.ticket_sla"]


def test_self_correction_fixes_a_failing_query(engine):
    llm = MockLLM(["```sql\nSELECT nme FROM gold.account_health WHERE health_band='at_risk'\n```",
                   "```sql\nSELECT name FROM gold.account_health WHERE health_band='at_risk'\n```"])
    r = NL2SQLAgent(engine, llm).ask("Which accounts are at risk?")
    assert r.ok and r.attempts == 2 and r.rows == [["Initech"]]
    assert "no such column" in llm.calls[1][-1]["content"]  # the error went back to the model


def test_without_self_correction_the_first_error_is_final(engine):
    llm = MockLLM(["SELECT nme FROM gold.account_health"])
    r = NL2SQLAgent(engine, llm).ask("names", self_correct=False)
    assert not r.ok and r.attempts == 1


def test_unsafe_sql_from_the_model_is_blocked_then_corrected(engine):
    llm = MockLLM(["DELETE FROM gold.account_health", "SELECT COUNT(*) FROM gold.account_health"])
    r = NL2SQLAgent(engine, llm).ask("how many accounts")
    assert r.ok and r.rows == [[3]] and "UnsafeSQL" in r.errors[0]


def test_rrf_and_metrics():
    fused = [d for d, _ in rrf([["a", "b"], ["b", "c"]])]
    assert fused == ["b", "a", "c"]  # in both lists beats first in one list
    assert recall_at_k(["x", "a", "y"], ["a", "b"], 5) == 0.5
    assert mrr(["x", "a"], ["a"]) == 0.5


def test_corpus_and_labels_are_consistent():
    docs = help_center_docs()
    ids = {d["doc_id"] for d in docs}
    assert len(docs) == 50 and len(EVAL) == 20
    assert all(set(rel) <= ids for _, rel in EVAL)


def test_hybrid_search_and_cited_answer():
    r = HybridRetriever(help_center_docs(), HashingEmbedder())
    top = [d["doc_id"] for d in r.search("saved search alerts stopped arriving", k=5)]
    assert "kb-003" in top or "res-003" in top
    out = answer("alerts stopped", r, MockLLM(["Alerts pause after 90 days without login [kb-003] [zz-999]."]))
    assert out["citations"] == ["kb-003"]  # unknown ids are dropped


def test_tools_over_rest(tmp_path, engine):
    tools = GtmTools(engine, HybridRetriever(help_center_docs(), HashingEmbedder()), llm=None)
    client = TestClient(create_app(GoldStore(tmp_path), tools))
    ok = client.post("/v1/tools/run_sql", json={"sql": "SELECT name FROM gold.account_health WHERE account_id=2"})
    assert ok.json()["rows"] == [["Globex"]]
    bad = client.post("/v1/tools/run_sql", json={"sql": "DROP TABLE gold.account_health"}).json()
    assert bad["ok"] is False and bad["error"].startswith("rejected")
    assert client.get("/v1/tools/account_health/3").json()["account"]["health_band"] == "at_risk"
    hits = client.post("/v1/tools/search_tickets", json={"query": "SSO login loop", "k": 3}).json()
    assert len(hits["results"]) == 3
    assert set(tools.timings) == {"run_sql", "account_health", "search_tickets"}
