"""CLI: python -m gtm_ai {ask,search,answer} ..."""
from __future__ import annotations

import argparse
import json
import os
import pathlib

from .llm import OpenAICompatLLM
from .rag import answer
from .tools import GtmTools

LAKEHOUSE = os.environ.get("GTM_LAKEHOUSE", str(pathlib.Path(__file__).resolve().parents[2] / "lakehouse"))


def main() -> None:
    p = argparse.ArgumentParser(prog="gtm_ai")
    p.add_argument("cmd", choices=["ask", "search", "answer"])
    p.add_argument("text")
    a = p.parse_args()
    t = GtmTools.from_env(LAKEHOUSE)
    if a.cmd == "ask":
        print(json.dumps(t.run_sql(question=a.text), indent=2, default=str))
    elif a.cmd == "search":
        print(json.dumps(t.search_tickets(a.text), indent=2))
    else:
        print(json.dumps(answer(a.text, t.retriever, OpenAICompatLLM()), indent=2))


if __name__ == "__main__":
    main()
