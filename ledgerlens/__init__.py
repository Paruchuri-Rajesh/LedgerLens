"""LedgerLens — AI agent for accounts-receivable (AR) collection and inquiry.

A reference implementation covering three capabilities for any billing /
collections operation:

1. Automated Outreach   — scan the AR ledger for overdue balances and
                          generate/dispatch personalized email reminders.
2. Account Inquiry (NLP)— let staff ask natural-language questions answered
                          via Claude tool-use over vetted, read-only DB tools.
3. Receivables Report   — consolidate balances due within the next N days.

The package is deliberately small and dependency-light so it can be read
end-to-end as a teaching artifact. Security and data-governance concerns
(PII masking, audit logging, least-privilege tools, prompt-injection
guardrails) are first-class, not afterthoughts.
"""

__version__ = "1.0.0"
