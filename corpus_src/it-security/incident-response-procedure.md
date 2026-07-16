---
doc_id: proc-sec-002
title: Security Incident Response Procedure
policy_code: PROC-SEC-002
department: security
version: "2.0"
status: active
audience: [all]
doc_type: procedure
effective_date: "2025-10-01"
owner: Security Engineering
---

# Security Incident Response Procedure (PROC-SEC-002, v2.0)

## Severity Levels

Security incidents are classified when they are reported and reclassified as facts emerge.

- P1 (Critical) — active compromise or data exposure in progress, for example ransomware, a leaked production credential, or confirmed unauthorized access to customer data.
- P2 (High) — likely compromise that is contained or not yet confirmed, for example a user who clicked a phishing link, or malware detected and quarantined on a laptop.
- P3 (Normal) — policy violations and suspicious activity without evidence of compromise, for example a lost badge or an unapproved software install.

## Response Steps

The formal response process has six steps, applied in order:

1. Report — anyone who suspects a security incident reports it immediately in the #security-incidents channel or to security@meridian.example. Do not investigate on your own first.
2. Acknowledge — the on-call security engineer acknowledges the report within 15 minutes for P1 (Critical) incidents and within 1 hour for P2 (High). P3 reports are acknowledged within 4 business hours.
3. Contain — isolate affected hosts from the network, revoke exposed tokens and credentials, and preserve evidence. Containment actions are logged in the incident channel.
4. Assess — the incident commander confirms severity, determines scope and impact, and decides whether customer data or availability is affected. Legal is engaged if customer notification may be required.
5. Eradicate and recover — remove the cause, restore systems from known-good state, and re-enable access with rotated credentials.
6. Review — a post-incident review is held within 5 business days of resolution, producing a written timeline and follow-up actions with owners.

## Phishing Reports

Phishing is the most common incident class. Report suspicious messages with the Report Phish button in Outlook. If a user clicked a link or entered credentials, treat the event as P2 (High) at minimum, reset the affected credentials immediately, and check sign-in logs for the account.

## Evidence Handling

Preserve evidence before changing anything: capture memory and disk images of affected hosts, export relevant logs, and record timestamps in UTC. Evidence is stored in the restricted incident evidence vault and access to it is logged. Never examine a suspect device on the open network; use the isolated forensics workstation provided by Security Engineering.

## Customer and Regulator Notification

If the assessment concludes that customer data was exposed, Legal determines notification obligations and timelines. Customer-facing communication is drafted jointly by Legal and Customer Success and approved by the VP of Customer Success. Regulator notifications, where required, are filed by Legal. Engineers must not discuss exposure details with customers directly.

## On-Call Rotation

Security Engineering staffs a 24x7 on-call rotation for incident response. The on-call engineer may pull in any service owner during containment; production access follows the break-glass rules in the Access Control Standard. Handovers happen at the weekly rotation boundary with a written summary of open items.

## Communication Rules

Incident details are shared on a need-to-know basis. Never discuss ongoing incidents in public channels or with external parties; external statements are made only by Legal and Communications.
