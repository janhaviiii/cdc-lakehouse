"""Value factories for synthetic GTM / CRM rows.

Everything is driven by one random.Random so a seed gives the same data.
"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from faker import Faker

INDUSTRIES = ["Software", "Financial Services", "Retail", "Healthcare", "Manufacturing",
              "Education", "Media", "Logistics", "Telecom", "Government"]
REGIONS = ["NA", "EMEA", "APAC", "LATAM"]
SEGMENTS = [("SMB", 0.55), ("MidMarket", 0.30), ("Enterprise", 0.15)]
TITLES = ["VP Sales", "Head of Talent", "Recruiting Manager", "Marketing Director",
          "CRO", "Sales Ops Manager", "HR Business Partner", "Demand Gen Lead",
          "Customer Success Manager", "CTO"]
LIFECYCLE = ["lead", "mql", "sql", "customer"]
OPEN_STAGES = ["prospecting", "qualification", "proposal", "negotiation"]
CLOSED_STAGES = ["closed_won", "closed_lost"]
STAGES = OPEN_STAGES + CLOSED_STAGES
PRODUCTS = ["Sales Navigator", "Recruiter", "Ads", "Learning", "Talent Insights"]
PRIORITIES = [("low", 0.25), ("normal", 0.45), ("high", 0.22), ("urgent", 0.08)]
SLA_HOURS = {"low": 168, "normal": 72, "high": 24, "urgent": 4}
REPS = [f"rep_{i:02d}" for i in range(1, 41)]

TICKET_TOPICS = {
    "Sales Navigator": ["Lead list export fails", "CRM sync is missing accounts",
                        "Saved search alerts stopped", "InMail credits not refreshed"],
    "Recruiter": ["Project pipeline not loading", "ATS integration error",
                  "Seat reassignment request", "Candidate notes missing"],
    "Ads": ["Campaign stuck in review", "Conversion tracking shows zero",
            "Invoice amount looks wrong", "Audience size too small"],
    "Learning": ["SSO login loop", "Course completion not reported",
                 "Admin report is empty", "License count mismatch"],
    "Talent Insights": ["Report timeout", "Data looks stale",
                        "Cannot share dashboard", "Filter by region is broken"],
}


def weighted(rng: random.Random, pairs):
    values, weights = zip(*pairs)
    return rng.choices(values, weights=weights, k=1)[0]


class Factory:
    def __init__(self, seed: int = 7):
        self.rng = random.Random(seed)
        self.fake = Faker()
        self.fake.seed_instance(seed)

    # ---------- accounts ----------
    def account(self, created_at: datetime) -> dict:
        r = self.rng
        segment = weighted(r, SEGMENTS)
        emp = {"SMB": r.randint(10, 200), "MidMarket": r.randint(200, 2000),
               "Enterprise": r.randint(2000, 50000)}[segment]
        revenue = Decimal(emp * r.randint(80_000, 250_000)).quantize(Decimal("0.01"))
        return dict(name=self.fake.company(), industry=r.choice(INDUSTRIES),
                    region=r.choice(REGIONS), segment=segment, employee_count=emp,
                    annual_revenue=revenue, created_at=created_at, updated_at=created_at)

    # ---------- contacts ----------
    def contact(self, account_id: int, created_at: datetime) -> dict:
        first, last = self.fake.first_name(), self.fake.last_name()
        return dict(account_id=account_id, first_name=first, last_name=last,
                    email=f"{first}.{last}{self.rng.randint(1, 999)}@example.com".lower(),
                    title=self.rng.choice(TITLES),
                    lifecycle_stage=self.rng.choices(LIFECYCLE, weights=[4, 3, 2, 2])[0],
                    created_at=created_at, updated_at=created_at)

    # ---------- opportunities ----------
    def opportunity(self, account_id: int, created_at: datetime, now: datetime,
                    closed_ok: bool = True) -> dict:
        r = self.rng
        if closed_ok and r.random() < 0.45:
            stage = r.choice(CLOSED_STAGES)
            close = created_at.date() + timedelta(days=r.randint(10, 90))
            close = min(close, now.date())
        else:
            stage = r.choices(OPEN_STAGES, weights=[4, 3, 2, 1])[0]
            close = now.date() + timedelta(days=r.randint(5, 120))
        amount = Decimal(r.randint(50, 2000) * 100).quantize(Decimal("0.01"))
        return dict(account_id=account_id,
                    name=f"{self.fake.bs().title()} ({r.choice(PRODUCTS)})"[:80],
                    owner=r.choice(REPS), stage=stage, amount=amount, close_date=close,
                    created_at=created_at, updated_at=created_at)

    # ---------- support tickets ----------
    def ticket(self, account_id: int, contact_id: int | None, created_at: datetime,
               now: datetime, allow_resolved: bool = True) -> dict:
        r = self.rng
        product = r.choice(PRODUCTS)
        priority = weighted(r, PRIORITIES)
        sla_due = created_at + timedelta(hours=SLA_HOURS[priority])
        status, resolved_at = r.choice(["open", "pending"]), None
        if allow_resolved and r.random() < 0.7:
            # Resolution time: mostly inside SLA, with a long tail that breaches.
            hours = r.lognormvariate(1.0, 1.1) * SLA_HOURS[priority] / 6
            resolved_at = created_at + timedelta(hours=hours)
            if resolved_at <= now:
                status = r.choice(["resolved", "closed"])
            else:
                resolved_at = None
        subject = r.choice(TICKET_TOPICS[product])
        body = f"{subject}. {self.fake.sentence(nb_words=14)} {self.fake.sentence(nb_words=10)}"
        return dict(account_id=account_id, contact_id=contact_id, product=product,
                    priority=priority, status=status, subject=subject, body=body,
                    created_at=created_at, sla_due_at=sla_due, resolved_at=resolved_at,
                    updated_at=resolved_at or created_at)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def past(rng: random.Random, now: datetime, max_days: int) -> datetime:
    return now - timedelta(seconds=rng.randint(60, max_days * 86400))


def today() -> date:
    return utcnow().date()
