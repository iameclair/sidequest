---
title: Sample price alert that has ended
slug: sample-expired-alert
description: A sample price alert past its end date, used to test the "This deal has ended" banner.
type: price_alert
published: 2020-01-02
expires: 2020-01-31
event: price_drop
facts:
  - {deal: "1005", snapshot: "2026-12-08"}
---
This is sample content used to test the site build.

An older offer from a provider. The buttons to buy are removed once an alert ends.

{{ deal_table(network="Northwind Mobile", limit=2) }}

{{ cheapest(network="Northwind Mobile") }}
