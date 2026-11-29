"""Synthetic help-center corpus (50 docs) and a labelled retrieval set (20 questions).

Docs:  20 how-to articles (one per product x known issue), 20 resolution notes (same issues,
       written the way an agent closes a ticket), 10 general policy articles.
Eval:  each question is a paraphrase a customer might write; labels are the doc ids that answer it.
"""
from __future__ import annotations

ISSUES = {
    "Sales Navigator": [
        ("Lead list export fails", "Exports over 2,500 leads time out. Split the list by account region, "
         "or ask an admin to enable bulk export. Check the CSV seat limit in Admin > Usage."),
        ("CRM sync is missing accounts", "The CRM sync skips accounts without a website domain. Add the domain "
         "in the CRM, then click Resync in Settings > CRM. Full resync can take 24 hours."),
        ("Saved search alerts stopped", "Alerts pause after 90 days without a login, or when the search has "
         "more than 1,000 results. Narrow the filters and turn the alert back on."),
        ("InMail credits not refreshed", "Credits refresh on the contract renewal day, not the first of the month. "
         "Unused credits roll over up to 3 months. Billing can apply a manual top-up."),
    ],
    "Recruiter": [
        ("Project pipeline not loading", "Large projects over 5,000 candidates load slowly. Archive old stages, "
         "clear the browser cache, and use the filtered pipeline view."),
        ("ATS integration error", "Most ATS errors are expired API tokens. Re-authorize the ATS partner in "
         "Admin > Integrations and confirm the sync user still has a seat."),
        ("Seat reassignment request", "Admins can reassign a seat in Admin > Users. History stays with the "
         "seat. Reassignment is limited to 2 times per seat per month."),
        ("Candidate notes missing", "Notes are hidden when the candidate was imported from another contract. "
         "Turn on note sharing across contracts in Admin settings."),
    ],
    "Ads": [
        ("Campaign stuck in review", "Reviews take up to 24 hours. Campaigns with landing pages that redirect "
         "or block crawlers stay in review. Fix the URL and resubmit."),
        ("Conversion tracking shows zero", "Check that the Insight Tag fires on the thank-you page and that the "
         "conversion window is 30 days. Ad blockers in testing hide conversions."),
        ("Invoice amount looks wrong", "Invoices include tax and currency conversion on the billing date. "
         "Compare with the billing center report. Disputes are open for 60 days."),
        ("Audience size too small", "Campaigns need at least 300 members. Remove narrow job title filters or "
         "add lookalike audiences to grow reach."),
    ],
    "Learning": [
        ("SSO login loop", "A login loop means the SAML assertion has the wrong audience URL. Update the "
         "entity ID in the identity provider and clear cookies."),
        ("Course completion not reported", "Completions sync every 6 hours. Videos must be watched to the end; "
         "skipping ahead does not count."),
        ("Admin report is empty", "Reports only include licensed learners. Check the date range and that the "
         "admin has the Reporting role."),
        ("License count mismatch", "Deactivated users keep a license for 30 days. Remove them in People > "
         "Deactivated to free the license now."),
    ],
    "Talent Insights": [
        ("Report timeout", "Reports with more than 10 locations time out. Split by region or use the saved "
         "report export, which runs in the background."),
        ("Data looks stale", "Talent pool data refreshes weekly on Sunday. Company reports refresh monthly."),
        ("Cannot share dashboard", "Sharing needs both users on the same contract. External sharing uses a "
         "PDF export instead."),
        ("Filter by region is broken", "Region filters use the member's stated location. Use the metro area "
         "filter for city level results."),
    ],
}

POLICIES = [
    ("SLA policy", "Urgent tickets get a reply within 4 hours, high within 24 hours, normal within 72 hours, "
     "low within 7 days. Breached tickets are escalated to the support lead."),
    ("Escalation path", "Escalate to tier 2 after two failed fixes or any data loss. Enterprise accounts can "
     "ask for a named support engineer."),
    ("Refund policy", "Annual contracts can be refunded pro rata within 30 days of renewal. Monthly plans "
     "are not refunded but can be cancelled any time."),
    ("Data retention", "Deleted records stay recoverable for 30 days, then are purged. Exports are kept for 7 days."),
    ("Account health score", "Health score is 0 to 100: pipeline 30 points, win rate 30 points, support load "
     "40 points. Below 40 is at risk and goes to the customer success manager."),
    ("Security review requests", "Send security questionnaires to the trust team. The SOC 2 report is shared "
     "under NDA within 5 business days."),
    ("Contract renewal process", "Renewal quotes go out 90 days before the end date. Seat changes after the "
     "quote need a new order form."),
    ("Priority definitions", "Urgent means a full outage for many users. High means a key feature is broken. "
     "Normal is a partial problem. Low is a question or request."),
    ("API rate limits", "Partner APIs allow 100 calls per minute per app. Bursts above the limit get HTTP 429; "
     "retry with backoff."),
    ("Onboarding checklist", "New customers get a kickoff call, admin training and a 30 day check-in. "
     "The customer success manager owns the plan."),
]


def help_center_docs() -> list[dict]:
    docs = []
    n = 0
    for product, issues in ISSUES.items():
        for title, fix in issues:
            n += 1
            docs.append({"doc_id": f"kb-{n:03d}", "source": "help_center", "product": product,
                         "title": f"{product}: {title}", "text": f"{title}. {fix}"})
            docs.append({"doc_id": f"res-{n:03d}", "source": "resolution", "product": product,
                         "title": f"Resolved: {title}",
                         "text": f"Customer reported: {title.lower()} in {product}. Root cause and fix: {fix} "
                                 f"Customer confirmed the fix and the ticket was closed."})
    for i, (title, text) in enumerate(POLICIES, 1):
        docs.append({"doc_id": f"pol-{i:03d}", "source": "policy", "product": "All",
                     "title": title, "text": text})
    return docs


# (question, relevant doc ids). Worded unlike the titles on purpose.
EVAL = [
    ("Our weekly emails for saved lead searches don't arrive anymore", ["kb-003", "res-003"]),
    ("Downloading a big list of prospects to CSV keeps failing", ["kb-001", "res-001"]),
    ("Some companies never show up in Salesforce after syncing", ["kb-002", "res-002"]),
    ("When do message credits for outreach come back?", ["kb-004", "res-004"]),
    ("Greenhouse connection throws an authorization error", ["kb-006", "res-006"]),
    ("How do I move a recruiter license to a new hire?", ["kb-007", "res-007"]),
    ("Comments on candidates disappeared after the merger", ["kb-008", "res-008"]),
    ("My ad has been pending approval for two days", ["kb-009", "res-009"]),
    ("Insight tag shows no conversions even though we have sales", ["kb-010", "res-010"]),
    ("The bill is higher than what the dashboard says", ["kb-011", "res-011"]),
    ("Can't launch because the target group is under the minimum", ["kb-012", "res-012"]),
    ("Okta sign in keeps redirecting back to the start", ["kb-013", "res-013"]),
    ("Learners finished videos but the report says incomplete", ["kb-014", "res-014"]),
    ("We removed people but still have no free seats for learning", ["kb-016", "res-016"]),
    ("Workforce report spins forever with many cities selected", ["kb-017", "res-017"]),
    ("Why is the talent pool number the same as last week?", ["kb-018", "res-018"]),
    ("How fast must we reply to an urgent ticket?", ["pol-001", "pol-008"]),
    ("Which accounts count as at risk for customer success?", ["pol-005"]),
    ("We got error 429 from the partner API", ["pol-009"]),
    ("Can we get money back after renewing the annual plan?", ["pol-003"]),
]
