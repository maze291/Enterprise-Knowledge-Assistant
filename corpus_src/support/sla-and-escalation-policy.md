---
doc_id: pol-sup-002
title: SLA and Escalation Policy
policy_code: POL-SUP-002
department: support
version: "2.2"
status: active
audience: [all]
doc_type: policy
effective_date: "2026-01-01"
owner: Customer Success
---

# SLA and Escalation Policy (POL-SUP-002, v2.2)

## Support Tiers and Priorities

Customer subscriptions include Silver, Gold or Platinum support. Customer cases are prioritized as follows:

- P1 — the service is down or unusable for the customer in production.
- P2 — a major feature is degraded but a workaround exists.
- P3 — general questions, minor bugs and configuration help.

Note that customer case priorities are distinct from Meridian's internal severity scale; this policy covers commitments to customers only.

## Response Time Commitments

First response times are measured from case creation, 24x7 for P1 and during business hours otherwise.

| Priority | Silver | Gold | Platinum |
| --- | --- | --- | --- |
| P1 | 4 business hours | 30 minutes | 15 minutes |
| P2 | 8 business hours | 4 business hours | 1 business hour |
| P3 | 2 business days | 1 business day | 4 business hours |

## Uptime Commitments and Service Credits

The monthly uptime commitment is 99.5% for Silver, 99.9% for Gold and 99.95% for Platinum, measured per calendar month on the status page.

| Tier | Uptime commitment | Credit if below commitment | Credit if below 99.5% |
| --- | --- | --- | --- |
| Silver | 99.5% | 10% of the monthly fee | 10% of the monthly fee |
| Gold | 99.9% | 10% of the monthly fee | 25% of the monthly fee |
| Platinum | 99.95% | 15% of the monthly fee | 30% of the monthly fee |

Credits are applied as a service credit to the customer's next invoice; they are never paid as cash refunds. Customers request credits within 30 days of the end of the affected month, and the request is validated against the status page record.

## Escalation Path

If a customer believes a case is not progressing, escalation follows this chain: the assigned support engineer, then the duty manager, then the VP of Customer Success. Platinum customers may also use their named technical account manager. Escalations are recorded on the case so the history is auditable.

## Maintenance Windows

Planned maintenance is announced at least 7 days in advance on the status page and does not count against uptime commitments when it stays inside the announced window. Emergency maintenance is announced as early as possible and does count against uptime.
