---
doc_id: proc-sup-001
title: Customer Refund Procedure
policy_code: PROC-SUP-001
department: support
version: "1.1"
status: active
audience: [all]
doc_type: procedure
effective_date: "2025-07-01"
owner: Customer Success
---

# Customer Refund Procedure (PROC-SUP-001, v1.1)

## Eligibility

Customers on annual prepaid plans may request a full refund within 30 days of the initial charge. After 30 days, refunds are pro-rated as a credit for the unused portion of the term and only where the customer is cancelling the subscription entirely. Monthly plans are not refunded; cancellation stops the next renewal instead.

Compensation for missed availability commitments is not handled as a refund — see the SLA and Escalation Policy (POL-SUP-002) for service credits.

## Approval

Support leads may approve refunds up to $500. Refunds above $500 require Finance approval, requested through the finance-approvals queue in MeridianHub with the customer account, amount and reason. Never promise a refund to a customer before the required approval exists.

## Processing

Approved refunds are processed in the Stripe dashboard against the original payment. Refunds reach the customer's payment method in 5 to 10 business days depending on their bank. Record the refund in the customer's account timeline with a link to the approval.

## Chargebacks

If a customer disputes a charge with their bank instead of contacting support, the case moves to the chargeback queue. Do not process a manual refund for a charge that is under dispute — the bank process supersedes it and a manual refund would pay the customer twice.

## Communicating with the Customer

Confirm in writing what was refunded, the amount and the expected arrival window. If a refund is declined, explain the applicable policy plainly and offer the closest available alternative, such as a pro-rated credit or an early cancellation date.
