# Account brief

Input: an account id.

1. Call `account_health(account_id)`.
2. Call `run_sql` for its open opportunities:
   `SELECT name, stage, amount, close_date FROM silver.opportunities WHERE account_id = <id> AND stage NOT IN ('closed_won','closed_lost') ORDER BY close_date`
3. Call `run_sql` for its open tickets:
   `SELECT ticket_id, product, priority, subject, sla_due_at FROM silver.support_tickets WHERE account_id = <id> AND status IN ('open','pending')`
4. For the highest priority ticket, call `search_tickets(subject)`.

Output, 5 lines max: health band and the main reason, open pipeline, top support risk with a cited fix, one next step.
