# Broadband data investigation (step 7a)

Checked: 9 December 2026. Publisher: Awin ID 3176487.

**Summary.** About 20 UK broadband advertisers are on Awin. None confirms providing a product feed. Ofcom's Connected Nations open data (Open Government Licence v3.0) gives area-level coverage shares only, never per provider. The Ofcom API's terms are not confirmed, so nothing here is built on it. Recommendation: a hand-maintained `config/broadband.yml` now, and a feed loader only if a provider later appears in Awin's Create-a-feed.

**How to read the dates.** The page-reading tool used for this research often returned a stored copy of a page, not a live one. Where it told me the copy's date, I give it as "copy of <date>". Treat every Awin rate below as "published at that date" and re-check inside your Awin account before relying on it. Awin pages also show only what the advertiser chose to publish. Almost none say how they treat new publishers. That is "not confirmed" throughout, and the only way to confirm is to apply and see.

## 1. Broadband programmes on Awin UK

Nothing I found says any of these will approve a brand-new, small site. The best signal is wording that names comparison sites as wanted (G.Network, Fastr, Virgin Media).

| Provider | Awin ID | Commission published (per new customer) | Comparison sites / new publishers | Product feed | Source (copy date) |
|---|---|---|---|---|---|
| Fastr (York only) | 131511 | £45 up to 1Gbps, £60 2Gbps, £80 5Gbps, £100 8Gbps | Page lists "broadband comparison websites" and deal publishers as preferred partners | Not mentioned | https://ui.awin.com/merchant-profile/131511 |
| G.Network (central London) | 130683 | Home 300: £45 rolling / £65 12-24 mth. Home 1: £65 / £85. Business tiers £125-£160 | Page says it offers comparison and deal sites a proposition and invites applications. Approval policy not stated | Not mentioned | https://ui.awin.com/merchant-profile/130683 |
| Trooli | 25528 | Residential £55 (150Mb), £65 (500Mb), £75 (900Mb), £90 (2Gb) | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/25528 |
| Hyperoptic (B2C) | 5737 | £45-£75 on 12/24-month contracts, £25-£55 rolling, by speed. 3-day cookie | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/5737 (copy of 26 Oct 2026) |
| Community Fibre (London only) | 19595 | £30 (50Mb), £40 (200Mb), £50 (500Mb), £60 (1Gb); TV and calls £10 each | Programme page rules out adult, gambling, violent and "not appropriate to our brand" sites. Comparison sites not named | Not mentioned | https://ui.awin.com/merchant-profile/19595 (copy of 8 Oct 2026); https://communityfibre.co.uk/affiliates |
| Lightning Fibre (South East England) | 119853 | £40 default, £55 and £70 higher tiers | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/119853 (copy of 22 Oct 2026) |
| toob (England) | 117433 | £20 | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/117433 (copy of 26 Oct 2026) |
| GoFibre (Scotland, north England) | 112018 | Rates not shown on the page | Allowed promotion types listed are Community, Content, Discount Code, Email, Loyalty (no explicit comparison type). Not stated otherwise | Not mentioned | https://ui.awin.com/merchant-profile/112018 |
| Connect Fibre | 114602 | Not shown | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/114602 |
| Zen Internet | 119927 | Not shown ("competitive") | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/119927 (copy of 12 Oct 2026) |
| giffgaff Broadband (Virgin Media's NexFibre areas) | 125076 | Not shown | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/125076 (copy of 20 Oct 2026) |
| Virgin Media | 6399 | Not shown | Price comparison sites are listed as a permitted affiliate type. Virgin can end a site's participation at its sole discretion | Not mentioned | https://ui.awin.com/merchant-profile/6399 (copy of 26 Oct 2026); https://www.virginmedia.com/the-edit/glossary/partner-with-us confirms Virgin Media uses Awin |
| BT Broadband | 3041 | £25 broadband, £20 TV (stack) | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/3041 |
| Sky | 11005 | £25 standalone broadband for most tiers | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/11005 (copy of 24 Oct 2026) |
| NOW (Sky) | 70762 | £25 (Fibre 100 shown) | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/70762 (copy of 26 Oct 2026) |
| Plusnet | 2973 | £25 fibre, £35 full fibre. Deeplinks must come from account manager or may not track | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/2973 (copy of 15 Oct 2026) |
| TalkTalk | 3674 | Not shown | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/3674 |
| Vodafone | 1257 | Not shown (tiered) | Not stated | Yes: Vodafone is in Awin's "enhanced telecoms feed" (mobile focus) | https://ui.awin.com/merchant-profile/1257 (copy of 26 Oct 2026) |
| The One Broadband | 119953 | Not shown | Not stated | Not mentioned | https://ui.awin.com/merchant-profile/119953 |
| MoneySupermarket Broadband | 25756 | £10 (a comparison site itself, low value) | n/a | Not mentioned | https://ui.awin.com/merchant-profile/25756 (copy of 24 Oct 2026) |

**Elsewhere (not Awin):**
- YouFibre: an aggregator page (not YouFibre itself) lists the Awin programme as "Closed" and Impact.com, BlueAff and Sale Gains as open. Commission not stated. Source: https://affi.io/m/youfibre. Confirm on Impact.com directly.
- Gigaclear: only found on Shopper.com ("instant approval", up to about EUR 9.58 per sale, active status not stated; the page contradicts itself on the rate). https://shopper.com/partnerships/gigaclear-com-affiliate-program. Not on Awin in my searches. Low confidence.
- Not confirmed: whether Sky, BT, TalkTalk or Vodafone also run on Impact or Partnerize. I did not find evidence either way. Confirm by asking Awin account managers.

**Product feeds.** No broadband advertiser page says it provides a feed. Awin does document a broadband/TV/landline feed format (download and upload speed, technology, monthly and upfront price, contract length, deep link): https://help.awin.com/developers/docs/telco-data-feeds-broadband-tv-and-landline.md (copy of 8 Dec 2026). But its overview page names no broadband advertisers (https://help.awin.com/developers/docs/enhanced-telco-data-feeds-overview). So: the format exists, whether any approved provider actually populates it is not confirmed. Confirm by joining a programme, then checking Create-a-feed in your Awin account for that merchant.

## 2. What Ofcom publishes

**Open data downloads (Connected Nations).** Source: https://www.ofcom.org.uk/siteassets/resources/documents/research-and-data/multi-sector/infrastructure-research/connected-nations-spring-2026/about-this-data-fixed-broadband-coverage-and-full-fibre-take-up-2026.pdf (copy; version 2 dated 7 July 2026, data snapshot January 2026).
- Format: CSV files. Licence: Open Government Licence v3.0 (free reuse, including commercial, with attribution).
- Geographies: UK and nations, local/unitary authority (361 rows), Westminster constituency, census output area, and postcode (121 files, one per postcode area, about 1.7 million rows, 165 MB).
- Content: counts and percentages of premises (homes and businesses) that can get each speed tier: superfast (30Mb+), ultrafast (100Mb+, 300Mb+), gigabit, full fibre. Also numbers unable to get decent broadband.
- Caveat in Ofcom's own notes: postcode and output-area files report gigabit-capable coverage but not full fibre, for commercial confidentiality. Full fibre appears at local authority level and above.
- Per-provider data: not provided. 52 fixed and 18 fixed-wireless providers submitted data, but all outputs are combined by area.
- Update frequency: roughly twice a year (Spring and Autumn releases). The downloads index page does not state a schedule (https://www.ofcom.org.uk/phones-and-broadband/coverage-and-speeds/data).

**Ofcom checker and API.**
- The checker website (https://checker.ofcom.org.uk/en-gb/about-checker) uses Ordnance Survey address data and shows only providers that have "expressly given permission" to be named. It says results are not definitive.
- Ofcom says fixed broadband and mobile data are "available for developers via an API" and links "Ofcom API terms of use 2025": https://www.ofcom.org.uk/phones-and-broadband/coverage-and-speeds/ofcom-checker. Sign-up at https://api.ofcom.org.uk/ (page of 9 Dec 2026 says the broadband API is unaffected by recent changes; the old mobile API closes 30 Nov 2026).
- Third-party summary of the API (not Ofcom's own page, stored copy of 2 Oct 2026): per-postcode lookup returning, for each address, predicted max speeds in three bands (basic, superfast, ultrafast), not provider names. Free self-serve sign-up but Ofcom approves each key; 100 calls a minute and 50,000 a month on the basic tier. https://raw.githubusercontent.com/api-evangelist/ofcom/refs/heads/main/skills/ofcom-check-broadband-coverage.md
- **Not confirmed:** the actual API terms. I could not open the PDF (https://www.ofcom.org.uk/siteassets/ofcom/phones-telecoms-and-internet/advice-for-consumers-/broadband-and-mobile-coverage-checker/ofcom-api-terms-of-use-2025.pdf). Whether a small affiliate site may use it, whether commercial use or caching is allowed, and display rules need reading in full before any use. Also, the 2018-era API FAQ warns results are predictions, not guarantees. Also unconfirmed: live scraping of the checker is not permitted or not; Ofcom's website terms page failed to load. Do not scrape.

## 3. Can provider-level availability by town be derived legitimately?

- From Ofcom open data: no. It never splits by provider, so you cannot say "Hyperoptic reaches Reading" from it.
- What you can honestly say from it: for a town (use a local authority such as Reading, or postcode areas), the share of homes that can get gigabit and, at local-authority level, full fibre. That is a fair "how good is broadband here" statistic and is legally free to use with attribution.
- Provider by provider: only from (a) each provider's own published coverage or "where we are" pages, which you would link to and cite by hand, (b) the provider's own postcode checker via a link out to it (a link is fine), or (c) a paid service. thinkbroadband sells a provider-level availability API, priced on application and aimed at live look-ups (https://www.thinkbroadband.com/broadband-availability-api). Not free; terms not confirmed.
- Limits: Ofcom's figures are predictions at a set date; a postcode being "covered" does not mean every address can order. Never claim "available at your address".

## 4. Recommendation

**Use a hand-maintained `config/broadband.yml` for now, not a feed.** Reasons: no feed confirmed for any small full-fibre provider; broadband headline prices change rarely; and your build rules already require a source link and "checked on" date for any number. Each entry: provider, package name, download/upload speed, technology, monthly price, price after any rise, upfront cost, contract months, `source_url`, `checked_on`. Apply the same 120-day staleness rule. If a provider later shows up in your Awin Create-a-feed, add a feed loader for that provider only.

**What town pages can honestly show:**
- Ofcom's local-authority figures: share of homes with gigabit and with full fibre (OGL, with attribution and the data date).
- A list of partner providers that publish a coverage page for that town, each with a link to their own "check your address" tool, and a hand-recorded "checked on" date. Include a provider only where its own page names the town or area.
- Headline packages from `broadband.yml` for those providers, with total cost over the contract, labelled "from" and "check at your address".
- Do not show "networks that reach this town" from inference. Do not generate a town page without a source for at least one provider there. The plan says to start with Reading; note that Reading is a single unitary authority, so Ofcom's local-authority file maps cleanly. Not confirmed: which partners serve Reading (Hyperoptic, Community Fibre are London-focused; Lightning Fibre covers the South East). Check each provider's coverage page.

**Next steps for the owner (in order):**
1. Apply on Awin to Hyperoptic (5737), Trooli (25528), Fastr (131511), G.Network (130683), Lightning Fibre (119853), Community Fibre (19595), toob (117433), GoFibre (112018): national or regional full-fibre builders with published rates.
2. Then Zen (119927), Connect Fibre (114602), Plusnet (2973), BT (3041), Sky (11005), NOW (70762), Virgin Media (6399): bigger names, likelier to reject. Wait until the SIM pages are live and showing clicks, as with iD Mobile.
3. In each application, say the site is a comparison and true-cost site. Mention the Ofcom data.
4. Apply to YouFibre on Impact.com and ask the Awin account managers whether any broadband advertiser feed exists for your ID.
5. Sign up for an Ofcom API key and read the 2025 API terms before building anything on it. Download the Ofcom local-authority CSV now (it needs no key).
6. Once approved, record each provider's headline packages in `config/broadband.yml` from their own site and note the date.
