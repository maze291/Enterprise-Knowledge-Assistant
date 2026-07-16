---
doc_id: guide-prod-001
title: Atlas Sync Administrator Guide
policy_code: GUIDE-PROD-001
department: product
version: "4.2"
status: active
audience: [all]
doc_type: guide
effective_date: "2026-03-01"
owner: Product Documentation
---

# Atlas Sync Administrator Guide (GUIDE-PROD-001, v4.2)

## What Atlas Sync Does

Atlas Sync keeps team files synchronized across desktops, mobile devices and the Meridian cloud. Administrators manage storage quotas, sharing rules and device policies from the Atlas admin console. Atlas Sync is a separate product from Atlas Connect, the identity bridge; they share the Atlas console but nothing else.

## Limits

The maximum single file size Atlas Sync will synchronize is 50 GB. Individual users have a default storage quota of 1 TB, adjustable per user or per group in the admin console. Folder hierarchies deeper than 40 levels are not synchronized.

## Deleted Files and Version History

Deleted files are recoverable from the trash for 30 days, after which they are purged permanently. File version history is kept for 180 days on business plans. Administrators can restore a user's deleted files from the admin console under Users > Data Tools.

## LAN Sync

When several devices on the same office network sync the same folders, Atlas Sync transfers blocks directly between them over the LAN instead of downloading repeatedly from the cloud. LAN sync is on by default and can be disabled per network in the admin console.

## Common Error Codes

| Error code | Meaning | Resolution |
| --- | --- | --- |
| ATLS-1001 | Authentication token expired | Sign out of the desktop client and sign back in |
| ATLS-2004 | Sync conflict: the same file changed on two devices | A conflicted copy is created next to the original; keep the version you want and rename or delete the other |
| ATLS-4012 | Storage quota exceeded | An administrator raises the user's quota in the admin console, or the user frees space |

## Selective Diagnostics

The desktop client writes sync logs under Help > Diagnostics. When opening a support ticket, attach the diagnostic bundle so the support team can see transfer and conflict history.
