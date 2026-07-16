---
doc_id: guide-sec-003
title: MeridianVPN Setup Guide
policy_code: GUIDE-SEC-RA
department: security
version: "1.0"
status: superseded
superseded_by: guide-sec-004
audience: [all]
doc_type: guide
effective_date: "2023-05-01"
owner: IT Service Desk
---

# MeridianVPN Setup Guide (GUIDE-SEC-RA, v1.0)

> **Status note:** MeridianVPN Classic was retired in December 2025 and this
> guide is kept for historical reference only. Remote access is now provided
> by Meridian ZTA — see the Zero Trust Access Guide.

## Overview

MeridianVPN Classic provided remote connections to internal systems by tunnelling traffic to the office network. A user connected the VPN client, authenticated, and received an internal IP address on the corporate network.

## Installing the Client

1. Download the MeridianVPN Classic client from the Software Center.
2. Install with default options and restart the laptop.
3. Import the configuration profile emailed by the IT service desk.
4. Start the client and choose the gateway closest to your region.

## Signing In

Sign in with your Meridian username and password, then approve the second-factor prompt. The session remained active for 12 hours, after which you had to reconnect. Split tunnelling was disabled: while connected, all traffic passed through the office network.

## Known Limitations

The VPN concentrators had a fixed capacity, and connections could be refused at peak times. Video calls over the tunnel were slow from some regions. These limitations are among the reasons the VPN was replaced by ZTA.

## Troubleshooting

If the client showed "gateway unreachable", the usual causes were hotel or airline Wi-Fi blocking the tunnel port, or an expired configuration profile. The IT service desk re-issued profiles on request.
