"""gRPC vs REST latency for the same query (account health by id), sequential, warm connections."""
from __future__ import annotations

import argparse
import json
import pathlib
import statistics
import time

import grpc
import httpx

from gtm_api.gen import gtm_gold_pb2 as pb
from gtm_api.gen import gtm_gold_pb2_grpc as pb_grpc

ROOT = pathlib.Path(__file__).resolve().parents[1]


def stats(xs: list[float]) -> dict:
    xs = sorted(xs)
    return {"n": len(xs), "p50_ms": round(statistics.median(xs), 3),
            "p95_ms": round(xs[int(0.95 * (len(xs) - 1))], 3)}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("-n", type=int, default=1000)
    p.add_argument("--warmup", type=int, default=100)
    p.add_argument("--accounts", type=int, default=200)
    a = p.parse_args()
    ids = [1 + i % a.accounts for i in range(a.n + a.warmup)]
    out = {}
    with grpc.insecure_channel("127.0.0.1:50051") as ch:
        stub = pb_grpc.GoldServiceStub(ch)
        lat = []
        for i, acc in enumerate(ids):
            t0 = time.perf_counter()
            try:
                stub.GetAccountHealth(pb.AccountHealthRequest(account_id=acc))
            except grpc.RpcError:
                pass  # deleted account: still a full round trip
            if i >= a.warmup:
                lat.append((time.perf_counter() - t0) * 1000)
        out["grpc"] = stats(lat)
    with httpx.Client(base_url="http://127.0.0.1:18000") as http:
        lat = []
        for i, acc in enumerate(ids):
            t0 = time.perf_counter()
            http.get(f"/v1/accounts/{acc}/health")
            if i >= a.warmup:
                lat.append((time.perf_counter() - t0) * 1000)
        out["rest"] = stats(lat)
    print(json.dumps(out, indent=2))
    (ROOT / "results" / "api_latency.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
