import grpc
import pytest
from fastapi.testclient import TestClient

from gtm_api.gen import gtm_gold_pb2 as pb
from gtm_api.gen import gtm_gold_pb2_grpc as pb_grpc
from gtm_api.grpc_server import build_server
from gtm_api.rest_app import create_app
from gtm_api.store import GoldStore


def test_store_reads_delta_and_filters(lakehouse):
    store = GoldStore(lakehouse)
    assert store.account_health(1)["health_band"] == "watch"
    assert store.account_health(999) is None
    rows, version = store.pipeline(stage="negotiation")
    assert [r["stage"] for r in rows] == ["negotiation"] and version == 0
    rows, _ = store.pipeline(from_date="2026-12-02", to_date="2026-12-31")
    assert len(rows) == 1 and rows[0]["close_date"] == "2026-12-02"


def test_rest_endpoints(lakehouse):
    client = TestClient(create_app(GoldStore(lakehouse)))
    r = client.get("/v1/accounts/2/health")
    assert r.status_code == 200 and r.json()["health_score"] == pytest.approx(95.7)
    assert client.get("/v1/accounts/404/health").status_code == 404
    sla = client.get("/v1/tickets/sla", params={"product": "Ads"}).json()
    assert sla["rows"][0]["sla_breached"] == 2


def test_grpc_and_rest_return_the_same_answer(lakehouse):
    store = GoldStore(lakehouse)
    server = build_server(store, port=0)  # port 0 = let the OS pick
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        with grpc.insecure_channel(f"127.0.0.1:{port}") as ch:
            stub = pb_grpc.GoldServiceStub(ch)
            g = stub.GetAccountHealth(pb.AccountHealthRequest(account_id=1))
            pipe = stub.ListPipeline(pb.PipelineRequest(stage="proposal"))
            with pytest.raises(grpc.RpcError) as err:
                stub.GetAccountHealth(pb.AccountHealthRequest(account_id=404))
            assert err.value.code() == grpc.StatusCode.NOT_FOUND
        rest = TestClient(create_app(store)).get("/v1/accounts/1/health").json()
        assert g.name == rest["name"] and g.health_score == pytest.approx(rest["health_score"])
        assert pipe.rows[0].total_amount == pytest.approx(40000.0)
    finally:
        server.stop(0)
