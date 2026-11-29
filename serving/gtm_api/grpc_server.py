"""gRPC implementation of gtm.v1.GoldService."""
from __future__ import annotations

from concurrent import futures

import grpc

from .gen import gtm_gold_pb2 as pb
from .gen import gtm_gold_pb2_grpc as pb_grpc
from .store import GoldStore

PIPE_FIELDS = ["close_date", "stage", "opportunity_count", "total_amount", "weighted_amount"]
SLA_FIELDS = ["product", "total_tickets", "open_backlog", "open_high_priority", "sla_breached",
              "open_breached", "breach_rate_pct", "avg_resolution_hours"]
HEALTH_FIELDS = ["account_id", "name", "segment", "region", "contacts", "open_pipeline", "won_deals",
                 "lost_deals", "open_tickets", "open_breached_tickets", "health_score", "health_band"]


def _pick(row: dict, fields: list[str]) -> dict:
    return {f: row[f] for f in fields if row.get(f) is not None}


class GoldService(pb_grpc.GoldServiceServicer):
    def __init__(self, store: GoldStore):
        self.store = store

    def GetAccountHealth(self, request, context):
        row = self.store.account_health(request.account_id)
        if row is None:
            context.abort(grpc.StatusCode.NOT_FOUND, f"account {request.account_id} not found")
        return pb.AccountHealth(**_pick(row, HEALTH_FIELDS))

    def ListPipeline(self, request, context):
        rows, v = self.store.pipeline(request.stage or None, request.from_date or None,
                                      request.to_date or None)
        return pb.PipelineResponse(rows=[pb.PipelineRow(**_pick(r, PIPE_FIELDS)) for r in rows],
                                   table_version=v)

    def GetTicketSla(self, request, context):
        rows, v = self.store.ticket_sla(request.product or None)
        return pb.TicketSlaResponse(rows=[pb.TicketSlaRow(**_pick(r, SLA_FIELDS)) for r in rows],
                                    table_version=v)


def build_server(store: GoldStore, port: int = 50051, workers: int = 8) -> grpc.Server:
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=workers))
    pb_grpc.add_GoldServiceServicer_to_server(GoldService(store), server)
    server.add_insecure_port(f"127.0.0.1:{port}")
    return server
