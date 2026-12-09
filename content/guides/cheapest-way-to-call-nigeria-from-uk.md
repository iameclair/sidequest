---
title: Cheapest way to call Nigeria from the UK
slug: cheapest-way-to-call-nigeria-from-uk
description: Options for calling Nigeria from a UK mobile, what to check before you pick a SIM, and how Lebara and Lyca Mobile handle calls to other countries.
type: guide
draft: true
published: 2026-12-09
updated: 2026-12-09
author: SnapInsight team
targets_search: cheapest way to call nigeria from uk
related:
  - Lebara Mobile
  - Lyca Mobile
  - /guides/best-uk-sim-for-calling-abroad/
---
<!--
TEMPLATE NOTE (not shown to visitors): this is the template for the "Calling one country from the UK"
pages. Nigeria is the worked example. To add another country (say Ghana):
1. Copy this file to content/guides/cheapest-way-to-call-ghana-from-uk.md.
2. Change every place the country name appears: title, slug, description, targets_search, the
   headings and sentences below, and the related link text. The search phrase pattern is
   "cheapest way to call <country> from uk".
3. Change nothing else in the shortcodes: provider_fact and deal_table are not country-specific.
   (If you later want per-country call facts in config/providers.yml, ask for a new fact name to
   be added in snapinsight/content/providers.py. Until then the "Calling other countries"
   summary fact is shared by all country pages.)
4. Fill in the owner's notes at the bottom for that country: the provider's own per-minute rate
   and bundle coverage for it, read on the day you publish, with the page link and the date.
5. Keep draft: true until it is filled in and `python -m snapinsight check-content` passes.
Do not type a rate or minutes figure into the page unless you read it on the provider's own page
that day. Prices of plans come from the deal_table shortcode.
-->
**Short answer:** the cheapest way depends on how often you call and on what your provider charges for Nigeria. Check three things: whether Nigeria is in a plan's included international minutes, what the per-minute rate is once those run out, and whether a calling app (like WhatsApp) would do the job for free over wifi.

## Option 1: a SIM whose plan includes calls to Nigeria

Providers that include international minutes usually include them for a named list of countries. Check that Nigeria is on the list for the exact plan you want, and what happens when the minutes run out.

- **Lebara Mobile:** {{ provider_fact(provider="Lebara Mobile", field="international_calls") }}
- **Lyca Mobile:** {{ provider_fact(provider="Lyca Mobile", field="international_calls") }}

Plans from these two providers today:

{{ deal_table(network="Lebara Mobile", limit=3) }}

{{ deal_table(network="Lyca Mobile", limit=3) }}

## Option 2: pay per minute

With any SIM, calls to Nigeria outside a bundle are charged by the minute. Mobile numbers and landlines may have different rates. Look up the rate for Nigeria on your provider's own rates page before you call, and write down the date.

## Option 3: a calling app

If the person you are calling has the same app and a data connection, a call over wifi uses your data, not your call minutes. It needs both of you to be online, so it does not replace a normal call to a basic phone.

## Before you decide

1. Work out how many minutes a month you really call.
2. Compare the total over the whole contract, not only the monthly price. Use the [true cost calculator](/tools/true-cost/).
3. Read [best UK SIM for calling abroad](/guides/best-uk-sim-for-calling-abroad/) for the general checklist.

<!--
OWNER'S NOTES TO ADD (not shown to visitors)
- Nigeria: read each provider's own rates page for calls to Nigeria (landline and mobile) and note the page link and today's date. Neither rate was confirmed in the research (docs/providers-research.md), so none is shown above.
- Whether Nigeria is covered by the international minutes in the plans you tested.
- A real test call to Nigeria on each SIM: cost shown afterwards, call quality, screenshot of the usage page.
- Optional: how your family in Nigeria prefer to be called (app or normal call).
-->
