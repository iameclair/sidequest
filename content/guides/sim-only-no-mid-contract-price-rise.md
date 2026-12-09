---
title: SIM deals with no mid-contract price rise
slug: sim-only-no-mid-contract-price-rise
description: How to find a SIM-only deal where the price does not go up during the contract, and how to check a provider's promise before you sign.
type: guide
draft: true
published: 2026-12-09
updated: 2026-12-09
author: SnapInsight team
targets_search: sim only no price rise
related:
  - /deals/30-day-sim-only/
  - /deals/12-month-sim-only/
  - Lebara Mobile
  - Lyca Mobile
---
**Short answer:** two kinds of plan avoid a rise inside the contract. A 30-day rolling plan has no contract to rise inside, though you should check how the provider treats it. A longer plan whose terms say the price is fixed for the whole contract also avoids one. You can only know by reading the provider's own terms, because it differs by provider.

## Option 1: a 30-day plan

A 30-day plan renews every month and you can leave at any time. See every one we track: [30-day SIM-only deals](/deals/30-day-sim-only/).

{{ deal_table(network="Lebara Mobile", limit=3) }}

{{ deal_table(network="Lyca Mobile", limit=3) }}

## Option 2: a longer plan with a fixed price

Some providers say the price is fixed for the whole contract. Look for that wording in the provider's terms, not just in an advert. Since January 2025 providers must state any rise during the contract in pounds and pence when you sign up. So if a provider says the price is fixed, the sign-up page should say so too.

Our tables show the "Total over contract" column: it counts any rise we have confirmed from the provider's terms. Where we have not, it says "Price rise not confirmed". See [what your SIM deal really costs after the April price rise](/guides/sim-deal-cost-after-april-price-rise/), and try the [true cost calculator](/tools/true-cost/).

## Questions to ask before you sign

1. Is the price fixed for the whole contract, or can it rise? By how much, in pounds and pence?
2. When does the rise take effect?
3. Do 30-day plans have the same rise?
4. Can I leave without penalty if the price rises?

Ofcom explains your rights on its page about [telecoms price rises](https://www.ofcom.org.uk/phones-and-broadband/saving-money/telecoms-price-rises-what-are-your-rights).

<!--
OWNER'S NOTES TO ADD (not shown to visitors)
- Fill in config/price_rises.yml for Lebara Mobile and Lyca Mobile, including the rolling_30_day_exempt field. Then the tables will show real totals, and you can say which providers (if any) you have confirmed as having fixed prices, with the link to their terms.
- Do NOT add a "no rise" list from memory. Only add a provider here after reading its own terms and recording it in price_rises.yml with yearly_rise_gbp: 0 and a source link.
- First-hand detail: screenshots of the price-rise wording at sign-up, for each SIM you buy.
-->
