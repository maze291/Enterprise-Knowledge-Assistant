---
doc_id: pol-sec-001
title: Password and MFA Policy
policy_code: POL-SEC-001
department: security
version: "3.0"
status: active
audience: [all]
doc_type: policy
effective_date: "2025-11-01"
owner: Security Engineering
---

# Password and MFA Policy (POL-SEC-001, v3.0)

## Password Requirements

The minimum password length is 14 characters. Long passphrases made of several words are encouraged over complex short strings; there is no requirement to include special characters. Passwords must be unique per system — never reuse your Meridian password on any external service.

Passwords are rotated only when compromise is suspected or confirmed, not on a fixed schedule. Forced periodic rotation was removed in v3.0 of this policy in line with current NIST guidance.

## Password Manager

All employees must store work credentials in the company-managed 1Password vault. Browser-native password storage is disabled on managed devices. Shared team credentials, where unavoidable, live in a shared 1Password vault owned by the team lead — never in documents, wikis or chat.

## Multi-Factor Authentication (MFA)

MFA is mandatory for every Meridian account. The approved MFA methods are FIDO2 hardware security keys and Meridian Authenticator push approval. FIDO2 hardware security keys are required for all production and administrative access. SMS one-time codes are not permitted as an MFA method because of SIM-swapping risk.

Register at least two MFA methods so a lost key does not lock you out. Hardware keys are issued by IT and replacements are requested in MeridianHub.

## Service Accounts and Secrets

Service accounts do not use passwords typed by humans; they authenticate with managed secrets stored in the secrets platform. Secrets must never be committed to source code repositories. Rotation of service credentials follows the Access Control Standard (STD-SEC-005).

## Lockout and Recovery

Ten consecutive failed sign-in attempts lock the account for 15 minutes. Account recovery is handled by the IT service desk after identity verification with a live video check; the service desk will never ask for your password or MFA codes.
