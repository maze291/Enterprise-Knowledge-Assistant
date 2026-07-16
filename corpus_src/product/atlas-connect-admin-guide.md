---
doc_id: guide-prod-002
title: Atlas Connect Administrator Guide
policy_code: GUIDE-PROD-002
department: product
version: "2.7"
status: active
audience: [all]
doc_type: guide
effective_date: "2026-02-01"
owner: Product Documentation
---

# Atlas Connect Administrator Guide (GUIDE-PROD-002, v2.7)

## What Atlas Connect Does

Atlas Connect is Meridian's identity bridge. It sits between a customer's identity provider (IdP) and Meridian applications, handling single sign-on and user provisioning. Atlas Connect is a separate product from Atlas Sync, the file synchronization product; they share the Atlas console but nothing else.

## Supported Protocols

Atlas Connect supports SAML 2.0 and OIDC for single sign-on, and SCIM 2.0 for automated user provisioning and deprovisioning. Certificates for SAML signing are managed on the Certificates tab of the Connect admin console and should be rotated before expiry.

## Setting Up an Identity Provider

Add the customer IdP under Identity > Providers, upload or fetch the IdP metadata, and map attributes for email, display name and group claims. Test with the built-in connection tester before enabling the provider for users. Provisioning via SCIM uses a bearer token generated per provider.

## Common Error Codes

| Error code | Meaning | Resolution |
| --- | --- | --- |
| ATLC-1001 | IdP metadata fetch failed | Check the metadata URL and confirm the customer firewall allows the fetch |
| ATLC-2004 | Clock skew detected: IdP and service clocks differ by more than 5 minutes | Enable NTP time synchronization on the affected host |
| ATLC-4012 | SAML signing certificate expired | Rotate the signing certificate on the Certificates tab and update the IdP |

## Session Rules

Default session length is 12 hours, configurable per application from 1 hour to 30 days. Administrators can revoke all sessions for a user from Users > Sessions, which forces re-authentication everywhere within one minute.

## Logs and Audit

Every sign-on decision is recorded with the provider, protocol, policy evaluated and outcome. Audit logs are retained for 12 months and can be streamed to a customer SIEM from Settings > Log Streaming.
