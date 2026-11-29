# Support triage

Input: a new ticket text.

1. Call `search_tickets(<ticket text>, k=5)`.
2. Pick the help-center article (`kb-*`) and resolution note (`res-*`) that match best.
3. Reply with: likely cause, steps to fix, and the SLA from the policy doc for this priority.
Cite every step with a doc id. If nothing matches, say so and suggest escalation (`pol-002`).
