---
doc_id: guide-sec-004
title: Zero Trust Access (ZTA) Guide
policy_code: GUIDE-SEC-RA
department: security
version: "2.0"
status: active
supersedes: guide-sec-003
audience: [all]
doc_type: guide
effective_date: "2026-01-05"
owner: Security Engineering
---

# Zero Trust Access (ZTA) Guide (GUIDE-SEC-RA, v2.0)

## Overview

Meridian ZTA (Zero Trust Access) is how employees reach internal systems when working remotely or from the office. Instead of a network tunnel, ZTA checks who you are and whether your device is healthy on every request, then grants access to specific applications only. ZTA replaced the retired MeridianVPN Classic client in December 2025.

## Getting Set Up

To set up ZTA on a managed device, follow these steps:

1. Install the Meridian ZTA client from the Software Center.
2. Enroll the device in MeridianHub under My Devices > Enroll.
3. Let the client run its device posture check, which verifies disk encryption is on and the operating system is patched to the current baseline.
4. Sign in with company SSO and tap your hardware security key when prompted.

Once enrolled, sign in with SSO and tap your hardware security key to reach internal applications; ZTA works from any network and there is no separate tunnel to start.

## Device Posture

Access is granted only from devices that pass posture checks. A device falls out of compliance when disk encryption is off, the OS is more than 30 days behind the patch baseline, or the ZTA client is out of date. Non-compliant devices see a remediation page explaining what to fix.

## Working from Public Networks

Hotel, cafe and airport Wi-Fi are fine to use with ZTA because every connection is encrypted end to end at the application layer. There is no need to look for a trusted network before starting work, but you should still follow the physical privacy guidance in the security awareness basics.

## Troubleshooting

If an application shows "access denied by policy", your role may not include that application — request access in MeridianHub. If the client reports a posture failure, follow the remediation page; most failures clear after installing pending OS updates and rebooting. For anything else, contact the IT service desk.
