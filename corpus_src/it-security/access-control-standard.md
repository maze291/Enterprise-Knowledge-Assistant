---
doc_id: std-sec-005
title: Access Control Standard
policy_code: STD-SEC-005
department: security
version: "1.2"
status: active
audience: [engineering, it]
doc_type: standard
effective_date: "2025-08-01"
owner: Security Engineering
---

# Access Control Standard (STD-SEC-005, v1.2)

**Audience:** Engineering and IT. This standard governs access to Meridian
systems and environments; customer-facing product roles are documented in the
product admin guides.

## Role-Based Access

Access is granted through roles, not to individuals directly. Each system defines a small set of roles (for example reader, operator, admin) and each role maps to entitlements. Standing broad access is avoided: the default for anything sensitive is time-boxed, task-scoped access.

## Requesting Access

All access requests are submitted in MeridianHub with a business justification and are approved by the resource's service owner. Approvals are recorded and auditable. Managers cannot approve access to systems they do not own.

## Production Access

Production access requires approval from the service owner, a FIDO2 hardware security key, and is granted as a time-boxed entitlement that expires after 90 days. Renewals repeat the same approval. Read-only production telemetry is available without elevated access through the observability stack, which should be the first choice for debugging.

## Break-Glass Access

For emergencies where the normal approval path is too slow, each production system has a break-glass account stored in the security vault. Using break-glass access pages the on-call security engineer automatically and requires a written justification within 24 hours, which is reviewed at the next post-incident review.

## Access Reviews

Service owners review all entitlements to their systems quarterly. Entitlements that are unused for 60 days are flagged for removal automatically. Leavers' access is revoked on their last working day through the joiner-mover-leaver workflow in MeridianHub.

## Secrets and Service Credentials

Service credentials are issued from the secrets platform with automatic rotation. Human accounts must never share credentials with service accounts. Committing a secret to a repository is treated as a security incident and the credential is rotated immediately.
