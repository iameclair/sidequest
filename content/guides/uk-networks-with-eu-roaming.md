---
title: Which UK networks include EU roaming?
slug: uk-networks-with-eu-roaming
description: What "EU roaming" means on a UK plan, why it varies, what limits to look for, and what the providers we have checked say.
type: guide
draft: true
published: 2026-12-09
updated: 2026-12-09
author: SnapInsight team
targets_search: free eu roaming uk networks
related:
  - Lebara Mobile
  - Lyca Mobile
  - /guides/esim-vs-roaming/
  - /travel-esim/
---
**Short answer:** it varies by provider and sometimes by plan, and the rules can change. A UK provider chooses whether to include roaming in the EU, which countries count, and what limit applies. So the only reliable answer is the one on your provider's own page for your plan. Below are the providers we have checked, with a source link and a date.

## What "EU roaming" means

Roaming is using your UK plan on a foreign network. "EU roaming" means a plan lets you use some or all of your calls, texts and data in EU countries without paying extra. Look for three things:

- **Which countries.** "Europe" and "the EU" are not the same list, and some plans include more countries than others.
- **The limit.** Many plans include a cap on how much data, calls or texts you can use abroad each month. This is often called a fair use limit (a cap that stops one person using far more than others).
- **What happens after the limit.** You may be charged by the megabyte or minute, or be cut off.

## What we have checked

| Provider | EU roaming |
|---|---|
| Lebara Mobile | {{ provider_fact(provider="Lebara Mobile", field="eu_roaming") }} |
| Lyca Mobile | {{ provider_fact(provider="Lyca Mobile", field="eu_roaming") }} |

We add more providers as we confirm each one from its own terms. If a provider is not listed here, we have not checked it yet, so check its own page.

## Protect yourself

Ofcom's advice is to check your package before you travel. Read [using your mobile abroad](https://www.ofcom.org.uk/phones-and-broadband/saving-money/using-your-mobile-abroad). If your plan does not cover where you are going, a travel eSIM may be cheaper. See [UK roaming vs travel eSIM](/guides/esim-vs-roaming/) and [all travel eSIMs](/travel-esim/).

<!--
OWNER'S NOTES TO ADD (not shown to visitors)
- Fill in eu_roaming for both providers in config/providers.yml. For Lyca the research found a terms page (17 July 2023) listing limits, and newer plan pages with different limits: use the current plan page, and say in the value that limits differ by plan.
- The plan wants this page to cover UK networks generally. Add rows for EE, O2, Vodafone, Three, giffgaff, Tesco Mobile and others once each has an entry in providers.yml (add the provider with an eu_roaming fact, then add a row using provider_fact). Do not add a row from memory.
- First-hand detail: if you travel to the EU, note what your SIM did abroad (data speed, any text from the provider on arrival, any charge). Screenshot the usage page.
-->
