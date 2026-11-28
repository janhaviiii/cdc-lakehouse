-- Account health score, 0 to 100. Three parts:
--   pipeline (30) = 30 * min(open_pipeline / 100000, 1)
--   wins     (30) = 30 * (won + 1) / (won + lost + 2)       -- smoothed win rate, new account = 15
--   support  (40) = 40 * max(0, 1 - (ticket_load + 2 * open_breached) / 10)
--     ticket_load = sum over open tickets of urgent 3, high 2, normal 1, low 0.5
-- Band: healthy >= 70, watch >= 40, else at_risk.
WITH opp AS (
  SELECT account_id,
         SUM(CASE WHEN stage NOT IN ('closed_won','closed_lost') THEN amount ELSE 0 END) AS open_pipeline,
         SUM(CASE WHEN stage = 'closed_won'  THEN 1 ELSE 0 END) AS won,
         SUM(CASE WHEN stage = 'closed_lost' THEN 1 ELSE 0 END) AS lost
  FROM ${src}.opportunities GROUP BY account_id
), asof AS (
  SELECT MAX(updated_at) AS as_of FROM ${src}.support_tickets
), tix AS (
  SELECT account_id,
         SUM(CASE WHEN status IN ('open','pending') THEN 1 ELSE 0 END) AS open_tickets,
         SUM(CASE WHEN status IN ('open','pending') THEN
               CASE priority WHEN 'urgent' THEN 3.0 WHEN 'high' THEN 2.0
                             WHEN 'normal' THEN 1.0 ELSE 0.5 END
             ELSE 0.0 END) AS ticket_load,
         SUM(CASE WHEN status IN ('open','pending') AND a.as_of > sla_due_at THEN 1 ELSE 0 END) AS open_breached
  FROM ${src}.support_tickets CROSS JOIN asof a GROUP BY account_id
), con AS (
  SELECT account_id, COUNT(*) AS contacts FROM ${src}.contacts GROUP BY account_id
), parts AS (
  SELECT a.account_id, a.name, a.segment, a.region,
         COALESCE(c.contacts, 0)                         AS contacts,
         CAST(COALESCE(o.open_pipeline, 0) AS DECIMAL(18,2)) AS open_pipeline,
         COALESCE(o.won, 0)                              AS won_deals,
         COALESCE(o.lost, 0)                             AS lost_deals,
         COALESCE(t.open_tickets, 0)                     AS open_tickets,
         COALESCE(t.open_breached, 0)                    AS open_breached_tickets,
         30.0 * LEAST(CAST(COALESCE(o.open_pipeline, 0) AS DOUBLE) / 100000.0, 1.0) AS pipeline_score,
         30.0 * (COALESCE(o.won, 0) + 1) / (COALESCE(o.won, 0) + COALESCE(o.lost, 0) + 2) AS win_score,
         40.0 * GREATEST(0.0, 1.0 - (COALESCE(t.ticket_load, 0) + 2 * COALESCE(t.open_breached, 0)) / 10.0)
                                                         AS support_score
  FROM ${src}.accounts a
  LEFT JOIN opp o ON o.account_id = a.account_id
  LEFT JOIN tix t ON t.account_id = a.account_id
  LEFT JOIN con c ON c.account_id = a.account_id
)
SELECT account_id, name, segment, region, contacts, open_pipeline, won_deals, lost_deals,
       open_tickets, open_breached_tickets,
       CAST(ROUND(pipeline_score, 2) AS DECIMAL(5,2)) AS pipeline_score,
       CAST(ROUND(win_score, 2)      AS DECIMAL(5,2)) AS win_score,
       CAST(ROUND(support_score, 2)  AS DECIMAL(5,2)) AS support_score,
       CAST(ROUND(pipeline_score + win_score + support_score, 1) AS DECIMAL(4,1)) AS health_score,
       CASE WHEN pipeline_score + win_score + support_score >= 70 THEN 'healthy'
            WHEN pipeline_score + win_score + support_score >= 40 THEN 'watch'
            ELSE 'at_risk' END AS health_band
FROM parts
