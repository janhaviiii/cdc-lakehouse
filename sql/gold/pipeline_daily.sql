-- Pipeline by stage per (expected) close day.
-- weighted_amount uses a fixed win probability per stage.
SELECT
  close_date,
  stage,
  COUNT(*)                              AS opportunity_count,
  CAST(SUM(amount) AS DECIMAL(18,2))    AS total_amount,
  CAST(SUM(amount * CASE stage
         WHEN 'prospecting'   THEN 0.10
         WHEN 'qualification' THEN 0.25
         WHEN 'proposal'      THEN 0.50
         WHEN 'negotiation'   THEN 0.75
         WHEN 'closed_won'    THEN 1.00
         ELSE 0.00 END) AS DECIMAL(18,2)) AS weighted_amount
FROM ${src}.opportunities
GROUP BY close_date, stage
