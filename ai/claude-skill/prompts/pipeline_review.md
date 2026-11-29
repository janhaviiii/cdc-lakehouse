# Weekly pipeline review

1. `run_sql`: `SELECT stage, SUM(opportunity_count) AS deals, SUM(total_amount) AS amount, SUM(weighted_amount) AS weighted FROM gold.pipeline_daily WHERE stage NOT IN ('closed_won','closed_lost') GROUP BY stage`
2. `run_sql`: deals closing in the next 14 days:
   `SELECT close_date, stage, opportunity_count, total_amount FROM gold.pipeline_daily WHERE close_date BETWEEN date('now') AND date('now', '+14 day') ORDER BY close_date`
3. `run_sql`: at-risk accounts with open pipeline:
   `SELECT name, open_pipeline, health_score FROM gold.account_health WHERE health_band = 'at_risk' AND open_pipeline > 0 ORDER BY open_pipeline DESC LIMIT 10`

Output: one table per query and three short bullets on what changed and what needs action.
