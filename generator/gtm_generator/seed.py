"""Bulk-load a starting dataset with COPY. Fast and repeatable (same seed, same rows)."""
from __future__ import annotations

import time

import psycopg

from .data import Factory, past, utcnow

# Small demo size. Scale up with --scale or the GTM_SCALE env var (10 = 10x rows).
BASE = {"accounts": 200, "contacts": 800, "opportunities": 2000, "support_tickets": 5000}


def _copy(cur, table: str, rows: list[dict]) -> None:
    cols = list(rows[0].keys())
    with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as cp:
        for row in rows:
            cp.write_row([row[c] for c in cols])


def seed(dsn: str, scale: float = 1.0, seed_value: int = 7, reset: bool = True) -> dict:
    f = Factory(seed_value)
    now = utcnow()
    n = {k: max(1, int(v * scale)) for k, v in BASE.items()}
    t0 = time.time()
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        if reset:
            cur.execute("TRUNCATE support_tickets, opportunities, contacts, accounts RESTART IDENTITY CASCADE")
        _copy(cur, "accounts", [f.account(past(f.rng, now, 720)) for _ in range(n["accounts"])])
        cur.execute("SELECT account_id, created_at FROM accounts ORDER BY account_id")
        accounts = cur.fetchall()

        def pick_account():
            aid, created = f.rng.choice(accounts)
            return aid, max(created, past(f.rng, now, 180))

        contacts = []
        for _ in range(n["contacts"]):
            aid, ts = pick_account()
            contacts.append(f.contact(aid, ts))
        _copy(cur, "contacts", contacts)

        opps = []
        for _ in range(n["opportunities"]):
            aid, ts = pick_account()
            opps.append(f.opportunity(aid, ts, now))
        _copy(cur, "opportunities", opps)

        cur.execute("SELECT contact_id, account_id FROM contacts")
        contacts_by_acct: dict[int, list[int]] = {}
        for cid, aid in cur.fetchall():
            contacts_by_acct.setdefault(aid, []).append(cid)
        tickets = []
        for _ in range(n["support_tickets"]):
            aid, _ts = pick_account()
            cids = contacts_by_acct.get(aid)
            cid = f.rng.choice(cids) if cids else None
            tickets.append(f.ticket(aid, cid, max(_ts, past(f.rng, now, 60)), now))
        _copy(cur, "support_tickets", tickets)
        conn.commit()
    return {"rows": n, "seconds": round(time.time() - t0, 2)}
