"""Live traffic: inserts, updates and deletes against Postgres at a fixed rate.

Each operation is its own transaction (autocommit), like a busy CRM app.
Deleting an account cascades to its contacts, opportunities and tickets, so the
CDC stream also carries cascaded deletes.
"""
from __future__ import annotations

import collections
import random
import time
from datetime import timedelta

import psycopg
from psycopg import errors

from .data import LIFECYCLE, OPEN_STAGES, Factory, utcnow


class IdPool:
    """Set of ids with O(1) add, remove and random pick."""

    def __init__(self, ids):
        self.items = list(ids)
        self.pos = {v: i for i, v in enumerate(self.items)}

    def add(self, v):
        if v not in self.pos:
            self.pos[v] = len(self.items)
            self.items.append(v)

    def remove(self, v):
        i = self.pos.pop(v, None)
        if i is None:
            return
        last = self.items.pop()
        if i < len(self.items):
            self.items[i] = last
            self.pos[last] = i

    def pick(self, rng: random.Random):
        return rng.choice(self.items) if self.items else None

    def __len__(self):
        return len(self.items)


# (operation, weight). Roughly 35% inserts, 53% updates, 12% deletes.
MIX = [
    ("insert_account", 2), ("insert_contact", 8), ("insert_opportunity", 10), ("insert_ticket", 15),
    ("update_opportunity", 20), ("update_ticket", 20), ("update_contact", 8), ("update_account", 5),
    ("delete_contact", 4), ("delete_opportunity", 4), ("delete_ticket", 3), ("delete_account", 1),
]

PK = {"accounts": "account_id", "contacts": "contact_id",
      "opportunities": "opportunity_id", "support_tickets": "ticket_id"}


def _insert(cur, table: str, row: dict) -> int:
    cols = list(row)
    cur.execute(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
        f"RETURNING {PK[table]}", [row[c] for c in cols])
    return cur.fetchone()[0]


class Traffic:
    def __init__(self, conn: psycopg.Connection, seed_value: int = 11):
        self.conn = conn
        self.f = Factory(seed_value)
        self.rng = self.f.rng
        self.pools = {}
        with conn.cursor() as cur:
            for t, pk in PK.items():
                cur.execute(f"SELECT {pk} FROM {t}")
                self.pools[t] = IdPool(r[0] for r in cur.fetchall())
        self.ops, self.weights = zip(*MIX)

    # ----- inserts -----
    def insert_account(self, cur):
        aid = _insert(cur, "accounts", self.f.account(utcnow()))
        self.pools["accounts"].add(aid)
        return 1

    def insert_contact(self, cur):
        aid = self.pools["accounts"].pick(self.rng)
        cid = _insert(cur, "contacts", self.f.contact(aid, utcnow()))
        self.pools["contacts"].add(cid)
        return 1

    def insert_opportunity(self, cur):
        aid = self.pools["accounts"].pick(self.rng)
        now = utcnow()
        oid = _insert(cur, "opportunities", self.f.opportunity(aid, now, now, closed_ok=False))
        self.pools["opportunities"].add(oid)
        return 1

    def insert_ticket(self, cur):
        aid = self.pools["accounts"].pick(self.rng)
        now = utcnow()
        tid = _insert(cur, "support_tickets", self.f.ticket(aid, None, now, now, allow_resolved=False))
        self.pools["support_tickets"].add(tid)
        return 1

    # ----- updates -----
    def update_opportunity(self, cur):
        oid = self.pools["opportunities"].pick(self.rng)
        r = self.rng.random()
        if r < 0.6:
            # Move one stage forward. From negotiation it closes won or lost.
            cur.execute("""
                UPDATE opportunities SET
                  stage = CASE stage
                    WHEN 'prospecting' THEN 'qualification'
                    WHEN 'qualification' THEN 'proposal'
                    WHEN 'proposal' THEN 'negotiation'
                    WHEN 'negotiation' THEN %s
                    ELSE stage END,
                  close_date = CASE WHEN stage = 'negotiation' THEN current_date ELSE close_date END
                WHERE opportunity_id = %s""",
                        ["closed_won" if self.rng.random() < 0.5 else "closed_lost", oid])
        elif r < 0.85:
            cur.execute("UPDATE opportunities SET amount = round(amount * %s, -2) "
                        "WHERE opportunity_id = %s", [self.rng.choice([0.8, 0.9, 1.1, 1.25]), oid])
        else:
            cur.execute("UPDATE opportunities SET close_date = close_date + %s "
                        "WHERE opportunity_id = %s AND stage = ANY(%s)",
                        [self.rng.randint(7, 30), oid, OPEN_STAGES])
        return cur.rowcount

    def update_ticket(self, cur):
        tid = self.pools["support_tickets"].pick(self.rng)
        cur.execute("""
            UPDATE support_tickets SET
              status = CASE status WHEN 'open' THEN 'pending'
                                   WHEN 'pending' THEN 'resolved'
                                   WHEN 'resolved' THEN 'closed' ELSE status END,
              resolved_at = CASE WHEN status = 'pending' THEN clock_timestamp() ELSE resolved_at END,
              priority = CASE WHEN status = 'open' AND random() < 0.1 THEN 'urgent' ELSE priority END
            WHERE ticket_id = %s""", [tid])
        return cur.rowcount

    def update_contact(self, cur):
        cid = self.pools["contacts"].pick(self.rng)
        cur.execute("UPDATE contacts SET lifecycle_stage = %s WHERE contact_id = %s",
                    [self.rng.choice(LIFECYCLE), cid])
        return cur.rowcount

    def update_account(self, cur):
        aid = self.pools["accounts"].pick(self.rng)
        cur.execute("UPDATE accounts SET employee_count = greatest(1, employee_count + %s) "
                    "WHERE account_id = %s", [self.rng.randint(-50, 200), aid])
        return cur.rowcount

    # ----- deletes -----
    def _delete(self, cur, table):
        v = self.pools[table].pick(self.rng)
        cur.execute(f"DELETE FROM {table} WHERE {PK[table]} = %s", [v])
        self.pools[table].remove(v)
        return cur.rowcount

    def delete_contact(self, cur):
        return self._delete(cur, "contacts")

    def delete_opportunity(self, cur):
        return self._delete(cur, "opportunities")

    def delete_ticket(self, cur):
        return self._delete(cur, "support_tickets")

    def delete_account(self, cur):
        return self._delete(cur, "accounts")

    def step(self) -> tuple[str, int]:
        op = self.rng.choices(self.ops, weights=self.weights, k=1)[0]
        table = {"account": "accounts", "contact": "contacts", "opportunity": "opportunities",
                 "ticket": "support_tickets"}[op.split("_", 1)[1]]
        try:
            with self.conn.cursor() as cur:
                n = getattr(self, op)(cur)
            if n == 0 and op.startswith(("update", "delete")):
                # Row was removed by a cascade earlier. Forget it.
                pass
            return op, n
        except (errors.ForeignKeyViolation, TypeError):
            # Parent was deleted between pick and insert. Skip this op.
            self.conn.rollback() if not self.conn.autocommit else None
            return op + "_skipped", 0


def run(dsn: str, rate: float, duration: float, seed_value: int = 11, log=print) -> dict:
    """Send `rate` operations per second for `duration` seconds."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        t = Traffic(conn, seed_value)
        counts: collections.Counter = collections.Counter()
        rows = 0
        start = time.perf_counter()
        i = 0
        next_log = start + 10
        while True:
            now = time.perf_counter()
            if now - start >= duration:
                break
            due = start + i / rate
            if due > now:
                time.sleep(min(due - now, 0.01))
                continue
            op, n = t.step()
            counts[op] += 1
            rows += max(n, 0)
            i += 1
            if now >= next_log:
                log(f"[live] {i} ops in {now - start:.0f}s ({i / (now - start):.0f}/s)")
                next_log += 10
        elapsed = time.perf_counter() - start
    return {"target_rate": rate, "ops": i, "rows_changed_direct": rows,
            "seconds": round(elapsed, 2), "achieved_rate": round(i / elapsed, 1),
            "by_op": dict(counts), "finished_at": utcnow().isoformat()}


_ = timedelta  # kept for callers that import it from here
