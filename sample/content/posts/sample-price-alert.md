---
title: Sample price alert from a provider
slug: sample-price-alert
description: A sample price alert that is still running, with live prices in a table.
type: price_alert
published: 2026-12-05
updated: 2026-12-08
expires: 2099-12-31
related:
  - Bluebird
event: price_drop
facts:
  - {deal: "1003", snapshot: "2026-12-08"}
---
This is sample content used to test the site build.

A provider has changed a plan. Today's cheapest plan from them:

{{ cheapest(network="Bluebird") }}

{{ deal_table(network="Bluebird", limit=2) }}
