# Provider facts research: Lyca Mobile UK and Lebara UK

Researched on 9 December 2026 (WebSearch and WebFetch). **For the owner to verify and copy into `config/providers.yml`.** Nothing here has been put in that file. Read each page yourself, then copy the value, the source link and the date you read it. A fact checked more than 120 days ago counts as "not confirmed" on the site.

How to read this: "Confirmed" means a provider's own page (or Ofcom's) said it in the words quoted. "Not confirmed" means I could not find it on the provider's own site or Ofcom, so anything I mention from third parties is a lead to check, not a fact to publish.

**Important limit of this research:** the research tool could not open most `lebara.co.uk` pages (they returned errors, or in one case the site's robots rules blocked the tool). I saw some Lebara page titles in search results but could not read their text. For Lebara, please open the pages marked "to read yourself" in a normal browser. Lyca's site opened fine.

## Lyca Mobile UK

| Fact (`providers.yml` field) | Finding | Status | Source (provider's own unless stated) |
|---|---|---|---|
| `network` | Lyca's own pages do not name the network. Its page about changing network says it is "working with the UK's number one mobile network" and a "new network partner", and its "Our Best Mobile Network Signal" page describes the network only in general terms. BT, which supplies the network service, said on 27 June 2023 that "Lyca Mobile customers will receive access to EE's 4G and 5G network". Lyca's eSIM article (2023) also says EE replaced O2 as its coverage partner. | **Not confirmed from Lyca's own site.** Confirmed by BT's own newsroom (BT owns EE), dated June 2023, which is 3.5 years old. Check Lyca's current terms or help pages for an up-to-date statement. | https://www.lycamobile.co.uk/en/general-faq/lyca-mobile-has-changed-to-a-new-and-improved-network/ (no network named) and https://newsroom.bt.com/lyca-mobile-partners-with-bt-wholesale-levelling-up-connectivity-speed-and-coverage-for-customers/ (names EE) |
| `eu_roaming` | Lyca's EU roaming terms page (dated 17 July 2023) says all current pay as you go and pay monthly plans come with EU roaming included as standard, with a fair usage limit per 30 days (a cap on how much you can use abroad). It does not list the countries on the page I could read. Newer plan pages say SIM-only plans include "inclusive EU roaming", and the pay as you go page says 30-day bundles come with "up to 35 GB of EU roaming data" but that individual plans have lower caps. | **Confirmed in outline, caps differ by plan and page date.** The exact caps and country list need reading off the current plan terms. | https://prepay.lycamobile.co.uk/?p=150784 and https://www.lycamobile.co.uk/paymonthly/en/bundles/sim-only-deals/ and https://www.lycamobile.co.uk/en/bundles/pay-as-you-go-sim-deals/ |
| `international_calls` | Lyca sells plans and bundles that include international minutes for named countries. Its help page says: "Your international minutes are for the specific countries included in your Lyca Mobile bundle", so calls to a country not listed in your bundle are not covered by those minutes. Its pay as you go page says its UK plans include international minutes without saying they cover every country. Lyca also has country-specific bundles (for example a Pakistan bundle) and a page on unlimited calls to Eastern Europe. | **Confirmed that international calling bundles exist.** Which countries each plan covers, and the rates for everything else, need reading off Lyca's current rates pages. Do not state minutes or rates until you have. | https://www.lycamobile.co.uk/en/general/can-i-use-these-minutes-to-call-other-countries/ and https://www.lycamobile.co.uk/en/bundles/pay-as-you-go-sim-deals/ |
| `credit_check` | Pay monthly SIM-only: "Yes, Lyca Mobile performs a credit check for pay monthly UK SIM only deals as part of the onboarding process." Pay as you go: "No, Lyca Mobile doesn't check your credit score when you're purchasing a SIM-only deal", and the 12 and 24 month pay as you go options come "with no credit checks and no hassle". | **Confirmed, and it differs by plan type.** Note the two pages describe different products (pay monthly versus pay as you go). | https://www.lycamobile.co.uk/paymonthly/en/bundles/sim-only-deals/ and https://www.lycamobile.co.uk/en/bundles/pay-as-you-go-sim-deals/ |
| `esim_supported` | Yes. Lyca's own pages mention "eSIM ready plans" on pay monthly and "instant eSIM activation" on pay as you go. Lyca's eSIM article (updated July 2023) says both pay as you go and pay monthly plans are available as eSIM on a compatible phone. | **Confirmed.** Whether every individual plan has an eSIM option still needs checking at sign-up. | https://prepay.lycamobile.co.uk/en/introducing-esim-in-uk-all-you-need-to-know/ and https://www.lycamobile.co.uk/paymonthly/en/bundles/sim-only-deals/ |

## Lebara UK

| Fact (`providers.yml` field) | Finding | Status | Source |
|---|---|---|---|
| `network` | Vodafone's press release of 8 June 2021 says Vodafone "has been chosen by Lebara to continue to be the host network" for Lebara Mobile under an exclusive deal of three and a half years (so it would have run out around the end of 2024), and that the partnership dates back to 2007. ISPreview (1 October 2025) says Lebara runs on Vodafone UK's platform. Lebara's own blog (August 2023) says only that it has "a reliable network because of its integration with one of 'the big four'" without naming Vodafone. | **Not confirmed from Lebara's own site or Ofcom.** Vodafone's own press release names Vodafone, but it is from 2021. To read yourself: the Lebara home page and help pages at https://www.lebara.co.uk/en/home.html and https://www.lebara.co.uk/en/help.html for a current statement. | https://www.vodafone.co.uk/newscentre/press-release/lebara-extends-mvno-partnership-with-vodafone/ (Vodafone's, 2021) |
| `eu_roaming` | Lebara's fair usage policy PDF lists "international roaming" among the services it covers but gives no EU terms, countries, caps or date. Search results show a Lebara page titled "Free EU Roaming" (https://www.lebara.co.uk/en/roaming/roaming-rate-finder.html) and plan pages whose titles mention EU roaming, but the tool could not open them. | **Not confirmed.** To read yourself: the "Free EU Roaming" page and the general terms at https://www.lebara.co.uk/en/terms-and-conditions.html. | https://www.lebara.co.uk/content/dam/lebara/markets/gb/en/assets/pdf/2022.06.13-lebara-fup-1-.pdf (no EU terms in it) |
| `international_calls` | Lebara's blog (August 2023) says "the majority of options with Lebara include around 100 international minutes for free before being charged at a reasonable rate". A page titled "Cheap International Calls" exists at https://www.lebara.co.uk/en/international-calls.html but could not be opened. | **Partly confirmed:** international minutes are included in most plans, per Lebara's 2023 blog. Countries covered, current allowance and per-minute rates are **not confirmed**. | https://blog.lebara.co.uk/a-guide-to-data-roaming/ |
| `credit_check` | Lebara's blog says: "Lebara's SIM-only plans do not involve credit checks." The post has no date. | **Confirmed by Lebara's blog, undated.** Look for the same statement in the sign-up terms before relying on it. | https://blog.lebara.co.uk/how-does-a-phone-contract-affect-your-credit-score/ |
| `esim_supported` | Lebara's community manager announced on 22 January 2026: "To start, eSIMs are available for new customers joining us with an Apple iPhone Air." and "For existing customers eSIMs are available on all handsets provided by Lebara." In February 2026 he added that "as long as the handset supports eSIMs then you can get one from Lebara", but that for new plans only the iPhone Air was available then and to confirm with support. ISPreview (1 October 2025) reported the same phased start. Lebara's help page "Help with eSIM" exists at https://www.lebara.co.uk/en/help/esim.html but could not be opened. | **Partly confirmed, and may be out of date:** eSIM support is limited and was rolling out in early 2026. What applies in December 2026 is **not confirmed**. To read yourself: the "Help with eSIM" page above. | https://community.lebara.co.uk/forum/welcome-what%E2%80%99s-new/4304-esims-are-now-available-to-lebara-customers (Lebara's, January and February 2026) |

## Switching: the PAC code and Text-to-Switch (Ofcom)

Ofcom's page "Switching mobile phone provider" (last updated 25 August 2026, per the page) says: text "PAC" to 65075 to keep your number; the code is valid for 30 days; your current provider must send it within one minute; your new provider must complete the switch within one working day. To switch without keeping your number, text "STAC" to 75075. Texting "INFO" to 85075 shows your contract status and any early exit charge. The guide on PAC codes uses these points and links to the page.

Source: https://www.ofcom.org.uk/phones-and-broadband/switching-provider/switching-mobile-phone-provider (read 9 December 2026).

## Other things I looked for and could not confirm

- Per-country call rates for either provider (needed for the Nigeria page): not confirmed. Neither provider's rates page could be read for Nigeria. The Nigeria draft therefore shows no rate and says so.
- Whether Lyca still names EE anywhere in its own terms: not found in the pages I could open.
- Lebara roaming country list and caps: not confirmed (pages unreadable).

## Notes for filling in `config/providers.yml`

- Use the provider names exactly as they appear in the feed (`Lyca Mobile`, `Lebara Mobile`). The shortcode matches ignoring capital letters.
- Write values as short plain-English sentences a visitor would read, for example a sentence that says which network it uses and what that network is. Do not paste marketing wording such as "number one network".
- `credit_check` differs for Lyca between pay monthly and pay as you go. Say so in the value rather than picking one.
- Re-read and re-date every fact within 120 days or the site goes back to "Not confirmed yet".

## New facts for the "What you get" strip (not researched yet)

The deal pages for a single provider show a small "What you get" strip: network, 5G, Wi-Fi calling, speed cap and EU roaming. Only facts that are confirmed (a value, a source link and a `checked_on` date within 120 days) are shown. A fact you leave empty is left out of the strip, and if nothing is confirmed the strip does not appear. Three fact fields were added to `config/providers.yml` as commented placeholders for Lyca Mobile and Lebara Mobile. **None of them has been researched yet.** Read each provider's own terms page before filling them in.

| Fact (`providers.yml` field) | What to write | Lyca Mobile | Lebara Mobile |
|---|---|---|---|
| `speed_cap` | The most the provider says data will run at, in plain English, or "No cap stated" if its own terms say there is none. Do not guess a number. | Not researched yet | Not researched yet |
| `five_g` | Whether plans include 5G at no extra cost, for example "Yes, included on all plans". If it differs by plan, say so. | Not researched yet | Not researched yet |
| `wifi_calling` | Whether calls over home Wi-Fi are supported, and on which phones if the provider says. | Not researched yet | Not researched yet |

`network` and `eu_roaming` already have notes in the tables above and also appear in the strip once confirmed.
