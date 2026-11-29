"""Start gRPC (port 50051) and REST (port 18000) in one process, sharing one GoldStore."""
from __future__ import annotations

import argparse
import os

import uvicorn

from .grpc_server import build_server
from .rest_app import create_app
from .store import DEFAULT_LAKEHOUSE, GoldStore


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--lakehouse", default=str(DEFAULT_LAKEHOUSE))
    p.add_argument("--grpc-port", type=int, default=50051)
    p.add_argument("--rest-port", type=int, default=18000)
    p.add_argument("--with-ai", action="store_true", help="also mount /v1/tools/* (needs ai/ deps)")
    a = p.parse_args()
    store = GoldStore(a.lakehouse)
    tools = None
    if a.with_ai or os.environ.get("GTM_WITH_AI") == "1":
        from gtm_ai.tools import GtmTools  # imported lazily: optional dependency
        tools = GtmTools.from_env(a.lakehouse)
    grpc_server = build_server(store, a.grpc_port)
    grpc_server.start()
    print(f"gRPC on 127.0.0.1:{a.grpc_port}, REST on 127.0.0.1:{a.rest_port}")
    try:
        uvicorn.run(create_app(store, tools), host="127.0.0.1", port=a.rest_port, log_level="warning")
    finally:
        grpc_server.stop(1)


if __name__ == "__main__":
    main()
