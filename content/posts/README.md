Dated posts (price alerts, round-ups, news, reviews, comparisons), published under /news/.
A `price_alert` needs an `expires` date. See docs/build-plan.md (phase 3).

Checked by `python -m snapinsight check-content` (see config/agent.yml). Extra front matter: `facts` (list of `{deal, snapshot}`; required for price_alert, roundup, review, comparison), `event` (e.g. `price_drop`; required for price_alert), `source_url` (required for news).

## News callouts: `affects` and `callout` (news posts only)

Optional front matter that puts a "What this means for your bill" box on the deal pages of the providers a news post is about:

```yaml
affects: [Lyca Mobile, Lebara]   # provider or network names, spelled as in the deals feed or broadband config
callout: Existing customers could see a change to their bill. Check your provider's message before deciding to stay.
```

- `affects` names must be names the site knows (the deals feed's merchant and network names in the latest snapshot, `config/providers.yml`, `config/broadband.yml`, travel eSIM providers in `config/deals.yml`). **An unknown name fails the checker** (not a warning), so a typo cannot silently make a callout that never shows. Matching ignores capitals.
- `callout` is one or two plain sentences, 280 characters at most, no links or HTML. **It may not contain any figure: no pounds, GB or MB, Mbps or Gbps, months or days, or percentages.** A computer cannot check a number written in a callout against the news source, so none is allowed; put figures in the post body, where the news rules apply. The claims rule (`banned_claims`) applies to it as to the body.
- A `callout` without `affects` fails (it would never show). `affects` without a `callout` is allowed but shows nothing.
- The box shows on SIM network pages and single-provider pages, travel eSIM pages that list a matching provider, and broadband provider pages. At most 2 per page, newest first, only for news published in the last `callout_days` days (90, set in `config/agent.yml`). Drafts never show. News stays human approved: the agent may propose `affects` and `callout`, but only names from a supplied list and a figure-free callout are kept, and the post still needs a person to merge it.
