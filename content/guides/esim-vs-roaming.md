---
title: UK roaming vs travel eSIM
slug: esim-vs-roaming
description: Should you use your UK plan abroad or buy a travel eSIM? How each works, what to check, and where to see today's travel eSIM prices.
type: guide
draft: true
published: 2026-12-09
updated: 2026-12-09
author: SnapInsight team
targets_search: esim vs roaming
related:
  - Lebara Mobile
  - Lyca Mobile
  - /travel-esim/
  - /guides/uk-networks-with-eu-roaming/
---
**Short answer:** if your UK plan includes roaming for the country you are visiting and the limit is enough for your trip, using it is the simplest option. If it does not, or the limit is too low, a travel eSIM (a data-only plan you install on your phone before a trip, with no plastic card) is often the way to avoid a big bill.

## How roaming works

Roaming means using your normal UK SIM on a foreign network. What it costs is decided by your provider, not by the country. Some plans include roaming in some countries up to a limit. Others charge for every minute and megabyte. Ofcom says that roaming can result in extra charges so you should check your package before you travel, and that providers must publish their roaming charges on their websites. Read Ofcom's page on [using your mobile abroad](https://www.ofcom.org.uk/phones-and-broadband/saving-money/using-your-mobile-abroad).

What two providers say about roaming in the EU:

- **Lebara Mobile:** {{ provider_fact(provider="Lebara Mobile", field="eu_roaming") }}
- **Lyca Mobile:** {{ provider_fact(provider="Lyca Mobile", field="eu_roaming") }}

## How a travel eSIM works

You buy a data plan for the country (or region) you are visiting, scan a code, and your phone uses it for data while abroad. You keep your normal UK SIM in the phone, so you can still get texts to your UK number, though calls and texts to it may be charged by your UK provider if you use roaming for them. Your phone needs to support eSIM.

Here is an example: the plans we track for Spain, from today's feed.

{{ esim_table(destination="Spain") }}

See [all travel eSIMs](/travel-esim/).

## Which to choose

| Situation | Usually better |
|---|---|
| Your plan includes roaming where you are going, and the limit is enough | Your UK plan |
| Your plan does not include roaming there | A travel eSIM |
| Short trip, mainly data (maps, messages) | A travel eSIM may be enough |
| You need calls on your UK number | Check your provider's roaming terms |

Before you travel, turn off data roaming on your UK SIM if you are relying on the eSIM, so your phone does not use the wrong one by mistake.

<!--
OWNER'S NOTES TO ADD (not shown to visitors)
- Fill in eu_roaming for Lebara Mobile and Lyca Mobile in config/providers.yml (docs/providers-research.md).
- Replace "Spain" with the destinations that actually have plans in the feed (check /travel-esim/ in a build). Add more esim_table blocks for the most popular countries.
- First-hand detail: buy and install a travel eSIM from Simbye; note how long it took, whether the phone needed a reboot, speed test abroad, and screenshots of the install steps. Also note what your UK SIM did while abroad.
- Add the Ofcom roaming alert rule in your own words only if you verify it on the Ofcom page (it said providers must send a message when you arrive abroad unless you opt out).
-->
