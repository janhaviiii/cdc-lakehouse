"""Call the same query over gRPC and REST and print both answers."""
from __future__ import annotations

import argparse

import grpc
import httpx

from .gen import gtm_gold_pb2 as pb
from .gen import gtm_gold_pb2_grpc as pb_grpc


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--account-id", type=int, default=1)
    p.add_argument("--grpc", default="127.0.0.1:50051")
    p.add_argument("--rest", default="http://127.0.0.1:18000")
    a = p.parse_args()

    with grpc.insecure_channel(a.grpc) as ch:
        stub = pb_grpc.GoldServiceStub(ch)
        print("gRPC  account health:", stub.GetAccountHealth(pb.AccountHealthRequest(account_id=a.account_id)))
        sla = stub.GetTicketSla(pb.TicketSlaRequest())
        print("gRPC  SLA products  :", [(r.product, r.open_backlog, r.sla_breached) for r in sla.rows])

    with httpx.Client(base_url=a.rest) as http:
        print("REST  account health:", http.get(f"/v1/accounts/{a.account_id}/health").json())
        print("REST  pipeline (negotiation):", len(http.get("/v1/pipeline", params={"stage": "negotiation"}).json()["rows"]), "rows")


if __name__ == "__main__":
    main()
