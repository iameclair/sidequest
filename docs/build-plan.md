# SnapInsight build plan: SIM and broadband deals site with a content agent

Written 9 December 2026 against commit `e8dd8c6` of `iameclair/sidequest`.
This file is the brief for an implementing agent (Claude Sonnet). Work through the phases in order, one pull request per phase.

---

## 1. What we are building and why

SnapInsight (snapinsight.co.uk) becomes a single-purpose site: **UK SIM-only, travel eSIM and broadband deals**, earning affiliate commission through Awin. The company-leads product is dropped.

The site wins by doing three things the big comparison tables do badly:

1. **Answering the one question that stops someone buying.** "Which network does Lebara use?", "Lebara vs Lyca", "best SIM for calling Nigeria".
2. **Showing the true cost.** Total paid over the whole contract, including the yearly price rise written into it, not just the month-one price.
3. **Showing price history.** "Lowest price in 90 days", "was £5 three weeks ago".

A **content agent** keeps the site fresh. Its governing rule:

> The agent publishes when something changed (a price, a deal, a piece of news, a calendar date). It never publishes just because it is a new day. On a quiet day it refreshes an existing page or does nothing.

Every number the agent publishes must be traceable to stored data. That is enforced by code, not by trusting the AI.

### Current partners (Awin publisher ID 3176487)

| Programme | Status | Notes |
|---|---|---|
| Lyca Mobile | Approved 9 Dec 2026 | SIM-only, strong on international calling |
| Lebara Mobile | Approved 9 Dec 2026 | SIM-only, strong on international calling |
| Simbye (ID 107814) | Approved | Travel eSIM, already wired into `config/deals.yml` |
| iD Mobile | Rejected 9 Dec 2026 | Reason: "site does not complement advertiser brand". Reapply after phases 0 to 3 are live |

Broadband programmes: none yet. Phase 7 starts with finding out what is available.

---

## 2. What exists today (read this before changing anything)

- **Static site on GitHub Pages**, built by `python -m snapinsight build-site`, run daily at 05:17 UTC by `.github/workflows/site.yml`. There is no server and no database.
- `snapinsight/deals/feed.py`: downloads the Awin product feed (`DEALS_FEED_URL` secret), parses rows into `Deal` records, applies filters. Data allowance and contract length are read from the product name when the feed has no column for them.
- `snapinsight/deals/esim.py`: same for travel eSIMs, grouped by destination.
- `snapinsight/site/build.py`: `SiteBuilder` renders Jinja templates from `templates/` into `_site/`, writes `sitemap.xml`, `robots.txt`, `CNAME`.
- `config/deals.yml`: feed column mapping and the list of comparison pages.
- `snapinsight/leads/`, `templates/leads.html`, `.github/workflows/leads-weekly.yml`, `tests/test_leads.py`, `sample/companies_sample.json`: the leads product. **To be removed in phase 0.**
- `--sample` mode builds the whole site from `sample/` with no keys. Tests use it. **Keep this working in every phase.**

**Nothing is stored between runs.** Each build only knows today's feed. Price history, change detection and "what have we already posted" all need storage, which phase 1 adds.

---

## 3. Working rules for the implementing agent

1. One phase = one branch = one pull request. Do not start a phase until the previous one is merged.
2. `pytest -q` and `python -m snapinsight build-site --sample --out _site` must both pass before opening a PR.
3. Tests never touch the network and never call an AI model. Use sample files and a fake writer.
4. Never hard-code or invent a price, allowance, speed or contract length anywhere: not in templates, not in sample content presented as real, not in guides. Real numbers come from the feed or from a config file with a source link and a "checked on" date.
5. All visitor-facing wording is plain English. No jargon like "MVNO" without explaining it in the same sentence.
6. Every page with an affiliate link keeps `rel="sponsored"` and the disclosure partial (`templates/_disclosure.html`).
7. If a decision in section 6 ("Open questions") blocks you, use the stated default and note it in the PR description. Do not stop and wait.
8. Keep new dependencies to a minimum. Each new one needs a line of justification in the PR.

---

## 4. Target shape

```
Daily workflow (GitHub Actions)
  1. Watcher   download feed -> save today's snapshot -> compare with yesterday -> list of events
  2. Editor    rules decide: new post / refresh a page / nothing
  3. Writer    AI model drafts from a small "facts" file only
  4. Checker   code confirms every number and link in the draft matches the facts -> pass or block
  5. Pull request opened (or auto-merged for approved low-risk post types)
  6. Site build publishes
```

New folders:

```
data/snapshots/        one JSON file per day of every deal's price (committed to git)
data/published.json    log of what the agent has posted, to stop repeats
content/guides/        evergreen pages (Markdown + front matter)
content/posts/         dated posts: price alerts, round-ups, news takes
config/price_rises.yml yearly in-contract rises per provider, with source links
config/agent.yml       thresholds, post types, auto-publish switches, news feeds
snapinsight/history/   snapshot store + change detection
snapinsight/content/   Markdown loading, shortcodes, checker
snapinsight/agent/     editor rules, writer, PR creation
```

Git is the database. The repo is public, so nothing secret goes in `data/`. Affiliate links are already public on the site, so storing them is fine.

---

## 5. Phases

### Phase 0: Remove the leads product and refocus the site

**Do**
- Delete `snapinsight/leads/`, `templates/leads.html`, `.github/workflows/leads-weekly.yml`, `tests/test_leads.py`, `sample/companies_sample.json`.
- Remove the `export-leads` and `send-leads` commands, `_fetch_week`, `DeliverySettings`, the leads arguments to `SiteBuilder.build`, `leads/stats.json`, and the Companies House, Stripe, S3 and SMTP environment variables from `site.yml`.
- Remove `boto3` from `requirements.txt`.
- Rewrite `templates/home.html` and `templates/about.html` so the first thing a visitor (and an Awin reviewer) sees is: "SnapInsight compares UK SIM-only, travel eSIM and broadband deals." Update navigation in `templates/base.html`.
- Update `templates/privacy.html` (no more subscriber data).
- Add three new static pages: `/contact/`, `/how-we-make-money/` (full affiliate disclosure), `/how-we-check-prices/` (explains daily price checks, that some drafts are written with AI assistance, and that every price is checked against the provider's feed before publishing).
- Rewrite `README.md` for the new scope.

**Done when**
- `grep -ri "leads\|companies house\|stripe" snapinsight templates .github` returns nothing relevant.
- Sample build has no `/leads/` page and no broken internal links (add a test that crawls `_site` for internal `href`s and asserts each target exists).

### Phase 1: Price history and change detection (the watcher)

**Do**
- `snapinsight/history/store.py`: write today's deals to `data/snapshots/YYYY-MM-DD.json` (id, name, merchant, network, price, upfront, data_gb, contract_months, url). Load any past day. Represent unlimited data as the string `"unlimited"` in JSON (`float("inf")` is not valid JSON).
- `snapinsight/history/diff.py`: compare two snapshots and return events: `price_drop`, `price_rise`, `new_deal`, `removed_deal`. Each event carries deal id, old and new values, and both dates.
- Per-deal stats: lowest price in the last 30 and 90 days, days at current price, first seen date.
- Guard against a broken feed: if today's snapshot has fewer than half of yesterday's deals, or zero, do not save it, produce no events, and fail the job loudly. A feed outage must not become a wave of "deal removed" posts.
- New command `python -m snapinsight snapshot`.
- Workflow: run `snapshot` before the build, then commit `data/` back to `main`. This needs `permissions: contents: write`. Commits made with the default `GITHUB_TOKEN` do not trigger another workflow run, so there is no loop.
- Show on deal tables: a "Lowest in 90 days" badge and "Was £X on <date>" where true. Show nothing when there is under 14 days of history.

**Done when**
- Tests cover: drop, rise, new, removed, unlimited-data round trip, broken-feed guard, badge appears only with enough history.
- Two `snapshot` runs on different sample files produce the expected events.

### Phase 2: True cost over the contract

**Do**
- `config/price_rises.yml`: per provider, the yearly in-contract rise in pounds, the month it applies, whether 30-day plans are exempt, `source_url`, `checked_on`. Since January 2025 providers must state these rises in pounds and pence at sign-up, so each one is a published fact that can be looked up. **A human fills this file in. Ship it with the structure and no invented values.**
- `total_contract_cost(deal, start_date)`: upfront + monthly price for each month + rises that fall inside the contract.
- Deal tables gain a "Total over contract" column. If a provider has no entry, show "Price rise not confirmed" and link to `/how-we-check-prices/`. Never guess.
- Entries with `checked_on` older than 120 days are treated as unconfirmed and logged as a warning in the build.
- A small calculator page `/tools/true-cost/` (plain JavaScript, no framework): monthly price, contract length, yearly rise -> total.

**Done when**
- Tests cover a 24-month contract crossing two April rises, a 12-month crossing one, a 30-day plan, a provider with no entry, and a stale entry.

### Phase 3: Content system (guides and posts)

**Do**
- Markdown files with front matter in `content/guides/` and `content/posts/`. Front matter: `title`, `slug`, `description`, `type` (`guide`, `price_alert`, `roundup`, `news`, `review`, `comparison`), `published`, `updated`, `author`, `targets_search`, `expires` (required for `price_alert`), `facts` (see phase 4).
- Add the `markdown` package for rendering.
- **Live-data shortcodes** so evergreen pages never contain typed-in prices: `{{ deal_table(network="Lebara", limit=5) }}`, `{{ cheapest(network="Lyca Mobile") }}`, `{{ esim_table(destination="Spain") }}`. They render from today's feed at build time.
- Routes: `/guides/<slug>/`, `/news/<slug>/`, index pages for both, and `/feed.xml` (RSS).
- Expired `price_alert` posts stay online but show a clear "This deal has ended" banner and drop their affiliate button.
- Sitemap `lastmod` uses each page's real `updated` date instead of today's date for everything.
- Article structured data (JSON-LD), a visible author line and "Last updated" date on every guide and post.
- Each deal page links to related guides, and each guide links to the relevant deal pages.

**Done when**
- A sample guide and a sample post render in the sample build; shortcodes show sample-feed data; RSS validates; an expired alert shows the banner.

### Phase 4: The checker (build this before the writer)

The checker is plain code. It runs on every pull request through `tests.yml`, so it gates posts written by a person exactly as it gates posts written by the agent.

**Do**
- `python -m snapinsight check-content [paths]` exits non-zero on any failure, with a readable reason per file.
- **Facts rule.** Any post of type `price_alert`, `roundup`, `review` or `comparison` carries a `facts` list in its front matter: each entry names a deal id and a snapshot date. Every money amount (£), data figure (GB/MB), contract length and speed in the body text must equal a value from those facts, or a value derived from them by a function the checker knows (total contract cost, saving between two prices). Anything else fails.
- **Links rule.** Outbound links must be: an affiliate link present in the referenced snapshot, an internal link that exists, or a domain on the allowlist in `config/agent.yml` (regulator and provider sites).
- **Claims rule.** Fail on absolute claims that cannot be proven: "cheapest in the UK", "best network", "guaranteed", "always", "never goes up". Configurable list.
- **Housekeeping rules.** Disclosure present; `price_alert` has `expires`; title and slug not already in `data/published.json`; no post repeats a deal + event already published within 14 days.
- **News rule.** `news` posts must link to their source, and may quote at most one short phrase from it.

**Done when**
- A test fixture exists for each rule with one passing and one failing example.
- `tests.yml` runs `check-content` over `content/`.

### Phase 5: The content agent (editor and writer)

**Do**
- `config/agent.yml`: thresholds and switches. Starting values: a drop counts if it is at least £1 or 10%; "lowest in 90 days" always counts; at most 1 new post a day and 4 a week; weekly round-up on Mondays; `auto_publish` false for every post type.
- **Editor** (`snapinsight/agent/editor.py`, rules, no AI): takes today's events plus the calendar and returns at most one job: `new_post`, `refresh_page` or `nothing`. Picks the single most notable event. Consults `data/published.json` so it never repeats itself.
- **Writer** (`snapinsight/agent/writer.py`): builds a small facts file for the job (the deals involved, their history stats, total contract cost, relevant guide links) and sends only that to the AI model, with instructions to write in plain English, state only what the facts support, and return structured output (title, description, body). The code then assembles the Markdown file and front matter. The model never writes front matter or links itself; the code inserts links from the facts.
- Model name and API key come from `config/agent.yml` and the `ANTHROPIC_API_KEY` secret. Check the current Anthropic API documentation for the right model ID and request format at build time rather than relying on memory.
- A `FakeWriter` for tests that returns fixed text.
- If the checker fails the draft, retry once with the failure reasons given to the writer. If it fails again, open no PR and log why.
- **News watcher:** RSS feeds listed in `config/agent.yml`. A new item matching keywords (price rise, Ofcom, a partner's name) becomes a `news` job. The writer gets the headline, summary and link only. News posts always need human approval.
- New workflow `agent.yml`, daily after the snapshot: runs the editor and writer, then opens a pull request titled with the post type and headline, with the facts file shown in the PR description so the reviewer can check numbers at a glance. Needs `contents: write` and `pull-requests: write`.
- `python -m snapinsight agent --dry-run --sample` prints what it would do.

**Done when**
- With sample snapshots containing a price drop, a dry run produces a `price_alert` draft that passes the checker.
- With no events, the result is `nothing` and no PR.
- With a deliberately wrong number injected by the fake writer, the checker blocks it and no PR is opened.

### Phase 6: Auto-publish for low-risk post types

Only after about four weeks of manually approved posts.

**Do**
- When `auto_publish` is true for a post type and the checker passes, the workflow merges its own PR. Only `price_alert` and deal-expiry updates are eligible. `review`, `comparison`, `news` and `guide` are never auto-published; make that a hard rule in code, not just a config default.
- A daily summary (GitHub Actions job summary) of what was published, refreshed or blocked.
- A kill switch: a repo variable `AGENT_PAUSED=true` stops all agent activity.

### Phase 7: Broadband

Broadband differs from SIMs in one big way: **a deal only exists where that provider's network reaches**. So the plain table matters less and "what can I get where I live" matters more.

**7a. Find out what data is available (investigation, no site changes).** Write findings to `docs/broadband-data.md`:
- Which broadband programmes on Awin UK accept new publishers, and which of them provide a product feed. Smaller full-fibre builders are the priority, since they are the most likely to approve a new site.
- What Ofcom publishes on broadband availability by postcode or area, in what format, and under what licence and usage limits. Read Ofcom's own documentation; do not assume.
- Recommend: feed, or a hand-maintained `config/broadband.yml` of each provider's headline packages with source links and "checked on" dates.

**7b. Build**, following what 7a found:
- `snapinsight/deals/broadband.py` with a `BroadbandDeal` record: provider, package, download and upload speed, technology (full fibre, part fibre, cable), monthly price, upfront cost, contract months, url.
- Pages under `/broadband/`: all deals, full fibre only, no-contract, by provider. Same history badges and true-cost column as SIMs (phases 1 and 2 must work for both; refactor shared parts instead of copying).
- Town pages `/broadband/<town>/` from one template: which networks reach the town, the cheapest deal from each partner available there, and total cost over the contract. Start with Reading and nine other towns. A town page is only generated when there is real availability data for it.
- Add `broadband` events to the watcher and post types to the agent.

### Phase 8: Cornerstone pages

These are the pages that earn. The agent drafts, the checker gates, and the owner adds first-hand detail (he will buy and test the SIMs). Each is a `guide` using shortcodes for all prices. Suggested order:

1. Which network does Lebara use? (`lebara network coverage`)
2. Which network does Lyca Mobile use? (`lyca mobile coverage`)
3. Lebara vs Lyca: which is better? (`lebara vs lyca`)
4. Lebara review (`lebara review`)
5. Lyca Mobile review (`lyca mobile review`)
6. Best UK SIM for calling abroad (`best sim for international calls uk`)
7. Calling one country from the UK: a template page per country (`cheapest way to call <country> from uk`)
8. Best SIM for international students (`best sim card for international students uk`)
9. New to the UK: getting a SIM without a credit check (`uk sim card no credit check`)
10. UK roaming vs travel eSIM (`esim vs roaming`)
11. Which UK networks include EU roaming? (`free eu roaming uk networks`)
12. What your SIM deal really costs after the April price rise (`mobile price rise 2027`). **Live by late January 2027.**
13. SIM deals with no mid-contract price rise (`sim only no price rise`)
14. How to keep your number when you switch (`how to get pac code`)
15. 30-day SIM vs 12-month contract (`1 month rolling sim vs 12 month`)

Broadband, once phase 7 is in: full fibre vs "fibre"; what speed do I need; how switching works; broadband with no mid-contract rise; social tariffs; one review per approved provider.

Facts in guides that are not prices (which network a provider runs on, roaming rules, per-minute call rates) go in a `config/providers.yml` file with `source_url` and `checked_on`, and are pulled in by shortcode. The same 120-day staleness rule applies. The search phrases above are estimates of how people word these searches and have not been checked for volume.

---

## 6. Open questions for the owner (defaults in brackets)

1. Which AI model should the writer use, and what monthly spend cap? [A mid-tier Claude model; cap at 2 model calls per day.]
2. Site name on Awin: the publisher profile is currently "Sidequest". [Owner renames it to SnapInsight and updates the description; not a code task.]
3. Should `/leads/` redirect anywhere? [No. The site is new and the page has no traffic worth keeping.]
4. Author name shown on guides and posts. ["SnapInsight team" until the owner supplies a name and short bio. A real named author is better for trust.]
5. News feeds to watch. [Ofcom's news feed plus the news pages of approved partners; owner adds more in `config/agent.yml`.]
6. Is storing daily snapshots in the public repo acceptable? [Yes.]

## 7. Jobs only the owner can do

- Rename the Awin publisher profile and description; choose telecoms categories.
- In Awin, create the product feed including Lyca and Lebara, and confirm `DEALS_FEED_URL` returns their products. Check the first line of the feed against `config/deals.yml -> columns`.
- Set up an email address on the domain (Cloudflare Email Routing is free) and set `CONTACT_EMAIL`.
- Add the `ANTHROPIC_API_KEY` secret before phase 5.
- Fill in `config/price_rises.yml` and `config/providers.yml` from each provider's own published terms.
- Buy a Lyca and a Lebara SIM, run speed tests, take sign-up screenshots for the reviews.
- Apply to broadband programmes on Awin now, so approvals are in hand by phase 7.
- Reapply to iD Mobile once phases 0 to 3 are live and there are clicks to show.

## 8. Things that would sink the site (guard against each)

| Risk | Guard |
|---|---|
| A wrong price is published | Checker facts rule (phase 4); expired alerts lose their button (phase 3) |
| Search engines judge the site as mass-produced AI pages | Event-driven posting, daily and weekly caps, human review of reviews, comparisons and news, first-hand testing |
| A feed outage triggers false "deal gone" posts | Broken-feed guard (phase 1) |
| Unprovable advertising claims | Checker claims rule; disclosure on every page |
| Out-of-date facts in guides | Sourced config files with a 120-day staleness rule |
| The agent runs away | Posting caps, `AGENT_PAUSED` switch, auto-publish off by default and limited by code to two post types |