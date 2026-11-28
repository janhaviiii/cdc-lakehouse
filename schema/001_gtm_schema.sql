-- GTM / CRM source schema.
-- Four tables that a sales, marketing and support team would touch every day.
-- This file is the single source of truth for the schema. The generator and
-- every downstream job read column names from here.

CREATE TABLE IF NOT EXISTS accounts (
    account_id      BIGSERIAL PRIMARY KEY,
    name            TEXT        NOT NULL,
    industry        TEXT        NOT NULL,
    region          TEXT        NOT NULL,          -- NA, EMEA, APAC, LATAM
    segment         TEXT        NOT NULL,          -- SMB, MidMarket, Enterprise
    employee_count  INTEGER     NOT NULL,
    annual_revenue  NUMERIC(14,2) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS contacts (
    contact_id      BIGSERIAL PRIMARY KEY,
    account_id      BIGINT      NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    first_name      TEXT        NOT NULL,
    last_name       TEXT        NOT NULL,
    email           TEXT        NOT NULL,
    title           TEXT        NOT NULL,
    lifecycle_stage TEXT        NOT NULL,          -- lead, mql, sql, customer
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS opportunities (
    opportunity_id  BIGSERIAL PRIMARY KEY,
    account_id      BIGINT      NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    name            TEXT        NOT NULL,
    owner           TEXT        NOT NULL,          -- sales rep
    stage           TEXT        NOT NULL,          -- prospecting, qualification, proposal,
                                                   -- negotiation, closed_won, closed_lost
    amount          NUMERIC(12,2) NOT NULL,
    close_date      DATE        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS support_tickets (
    ticket_id       BIGSERIAL PRIMARY KEY,
    account_id      BIGINT      NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    contact_id      BIGINT      REFERENCES contacts(contact_id) ON DELETE SET NULL,
    product         TEXT        NOT NULL,          -- Sales Nav, Recruiter, Ads, Learning, Talent Insights
    priority        TEXT        NOT NULL,          -- low, normal, high, urgent
    status          TEXT        NOT NULL,          -- open, pending, resolved, closed
    subject         TEXT        NOT NULL,
    body            TEXT        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    sla_due_at      TIMESTAMPTZ NOT NULL,          -- created_at + SLA hours for the priority
    resolved_at     TIMESTAMPTZ,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_contacts_account      ON contacts(account_id);
CREATE INDEX IF NOT EXISTS idx_opps_account          ON opportunities(account_id);
CREATE INDEX IF NOT EXISTS idx_tickets_account       ON support_tickets(account_id);
CREATE INDEX IF NOT EXISTS idx_tickets_contact       ON support_tickets(contact_id);

-- Keep updated_at honest on every UPDATE, no matter who writes.
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at := clock_timestamp();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['accounts','contacts','opportunities','support_tickets'] LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS trg_%1$s_updated_at ON %1$s', t);
        EXECUTE format('CREATE TRIGGER trg_%1$s_updated_at BEFORE UPDATE ON %1$s
                        FOR EACH ROW EXECUTE FUNCTION set_updated_at()', t);
    END LOOP;
END $$;
