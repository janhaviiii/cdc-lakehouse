-- Ticket backlog and SLA breach per product.
-- "as_of" is data time (latest ticket update), not wall-clock time.
-- That keeps the result the same no matter when the job runs, so batch and stream can be compared.
WITH asof AS (
  SELECT MAX(updated_at) AS as_of FROM ${src}.support_tickets
), t AS (
  SELECT s.*, a.as_of,
         s.status IN ('open', 'pending')              AS is_open,
         COALESCE(s.resolved_at, a.as_of) > s.sla_due_at AS is_breached
  FROM ${src}.support_tickets s CROSS JOIN asof a
)
SELECT
  product,
  COUNT(*)                                                         AS total_tickets,
  SUM(CASE WHEN is_open THEN 1 ELSE 0 END)                         AS open_backlog,
  SUM(CASE WHEN is_open AND priority IN ('high','urgent') THEN 1 ELSE 0 END) AS open_high_priority,
  SUM(CASE WHEN is_breached THEN 1 ELSE 0 END)                     AS sla_breached,
  SUM(CASE WHEN is_open AND is_breached THEN 1 ELSE 0 END)         AS open_breached,
  CAST(ROUND(100.0 * SUM(CASE WHEN is_breached THEN 1 ELSE 0 END) / COUNT(*), 2) AS DECIMAL(6,2))
                                                                   AS breach_rate_pct,
  CAST(ROUND(AVG(CASE WHEN resolved_at IS NOT NULL
                      THEN (unix_micros(resolved_at) - unix_micros(created_at)) / 3600000000.0 END), 2)
       AS DECIMAL(12,2))                                           AS avg_resolution_hours,
  MAX(as_of)                                                       AS as_of
FROM t
GROUP BY product
