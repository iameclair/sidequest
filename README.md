# SnapInsight

**snapinsight.co.uk** compares UK SIM-only, travel eSIM and broadband deals. Broadband is "coming soon" and has no data yet. The site earns affiliate commission through Awin when visitors click through to a provider and buy.

It is a static website built by Python and published on GitHub Pages. There is no server and no database. The full roadmap is in [`docs/build-plan.md`](docs/build-plan.md).

```
Daily 05:17 UTC ─► site.yml   download Awin product feed ─► build pages ─► GitHub Pages
On push / PR    ─► tests.yml  pytest + sample-data site build
```

## Try it locally (no keys needed)

```bash
pip install -r requirements.txt pytest
pytest -q
python -m snapinsight build-site --sample --out _site
python -m http.server 8000 -d _site        # open http://localhost:8000
```

`--sample` builds the whole site from the files in `sample/` (made-up providers and prices). It is for local testing only; the live workflow never uses it.

## Secrets and variables

Set these in the repo under Settings, Secrets and variables, Actions.

| Name | Kind | What it is |
|---|---|---|
| `DEALS_FEED_URL` | secret | Download URL of your Awin product feed (CSV, gzip is fine) |
| `CONTACT_EMAIL` | variable | Address shown on the contact and privacy pages (default `hello@<domain>`) |
| `SITE_DOMAIN` | variable | Default `snapinsight.co.uk` |

Until `DEALS_FEED_URL` is set, `/deals/` and `/travel-esim/` show plain buying guides, so the site never shows made-up deals.

## Setup checklist

### 1. Repo and domain
1. Use a **public** repo (GitHub Pages on a free plan needs one; secrets stay private).
2. Repo Settings, Pages, Source: **GitHub Actions**.
3. At your domain registrar, point snapinsight.co.uk at GitHub Pages:
   - four `A` records for `@`: `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`
   - a `CNAME` record for `www` pointing to `<your-github-username>.github.io`
4. Settings, Pages, Custom domain: `snapinsight.co.uk`, then tick **Enforce HTTPS** once the certificate is issued. (The build writes the `CNAME` file for you.)

### 2. Deals feed (once Awin approves you)
1. In Awin, create a product feed for the approved programmes and copy the download URL into the `DEALS_FEED_URL` secret.
2. Open the feed and check its first line against `config/deals.yml`, `columns`. If the feed has dedicated columns for data allowance or contract length, put their names there; otherwise they are read from the product name.
3. Add or edit comparison pages in `config/deals.yml`, `pages`. Each one becomes a page.
4. Travel eSIM advertisers (for example Simbye) come through the same feed. List them under `travel_esim.merchants` in `config/deals.yml` and they are kept out of the SIM-only tables and shown at `/travel-esim/`, one page per destination.

### 3. The content agent (optional, off until you add a key)
The agent (`.github/workflows/agent.yml`, daily at 06:41 UTC, after the site build saves the day's prices) looks at what changed and, only when something is worth saying, drafts a post and opens a pull request for you to read. It does not publish on its own unless you switch auto-publish on (see below); `auto_publish` is false for every post type in `config/agent.yml`.

1. Add the repository secret `ANTHROPIC_API_KEY` (Settings, Secrets and variables, Actions). Without it the agent job finishes successfully and says it skipped.
2. Settings, Actions, General, Workflow permissions: tick **Allow GitHub Actions to create and approve pull requests**. Without it the job cannot open the pull request.
3. Pull requests opened with the built-in `GITHUB_TOKEN` do **not** start other workflows, so the Tests workflow will not run on them. That is why the agent job runs `check-content` itself before it pushes. Close and reopen the pull request if you want the Tests workflow to run as well.
4. Check `model` in `config/agent.yml` against Anthropic's model list, and add news feeds under `news_feeds` (none are set; see the comment in the file).

What it does, in order: the editor (plain rules in `snapinsight/agent/editor.py`, no AI) picks at most one job a day; the writer sends a small facts file (never links) to the model and builds the Markdown itself; the content checker blocks any draft whose numbers, links or claims do not match the stored data; a blocked draft is retried once, then dropped with the reason in the job summary. Limits: 1 post a day, 4 a week, 2 model calls per run, no repeat for the same deal within 14 days.

#### Auto-publish (leave it off for about four weeks)
Every agent post is a pull request that you read first. Only after roughly four weeks of posts you have approved by hand should you consider switching on auto-publish, and only for the low-risk kinds.

- **How it works.** When `auto_publish` is `true` for the job's post type and the content checker has passed, the workflow merges its own pull request (squash merge, through the GitHub REST API, using `GITHUB_TOKEN`). Merges made with `GITHUB_TOKEN` do not start the site workflow, so the agent job then starts it by hand (`workflow_dispatch`, which is why the job has `actions: write`). If the merge fails (for example a branch protection rule), the pull request simply stays open for you.
- **Hard limits, in code, not config.** Only `price_alert` and `deal_expiry` can ever auto-publish (the list is `AUTO_PUBLISH_ALLOWED` in `snapinsight/agent/autopublish.py`, checked by one function, `is_auto_publish_eligible`). `roundup`, `news`, `review`, `comparison`, `guide` and anything else always wait for a person, even if `config/agent.yml` says `true`; the agent logs a warning if it does.
- **Deal-expiry updates.** When a price alert from the last 14 days is for a deal that has since gone up in price or been removed, the agent (plain code, no AI) sets that post's `expires` and `updated` front matter to today and opens a `deal_expiry` pull request. The post then shows the "This deal has ended" notice and loses its buy button. The notice appears once the date has passed, so a site build later on the same day still shows the alert as live until the next day's build.
- **Switching on.** In `config/agent.yml` set `auto_publish.price_alert` and/or `auto_publish.deal_expiry` to `true`. Check Settings, Actions, General allows the workflow to merge pull requests and that no branch protection rule blocks it.
- **Daily summary.** Each run writes a job summary (the run's page in the Actions tab) saying which one it was: published, refreshed, waiting for review, blocked (with the checker's reasons), skipped (a posting cap), paused, or nothing to do.
- **Kill switch.** Set the repository variable `AGENT_PAUSED` to `true` (Settings, Secrets and variables, Actions, Variables). The workflow then does nothing and the summary says it is paused. The command line respects the same environment variable, so `AGENT_PAUSED=true python -m snapinsight agent` also stops. Delete the variable or set it to `false` to restart.

Try it locally with no key and no network: `python -m snapinsight agent --dry-run --sample`.

## Things to keep right
- **Affiliate links** carry `rel="sponsored"`, and every page with one shows the disclosure note (`templates/_disclosure.html`).
- **No invented facts.** Prices, allowances and contract lengths come from the feed. Where something cannot be confirmed, the page says so.
- **Scheduled runs can start late** (GitHub delays them when busy), and schedules in a repo with no activity for 60 days get paused. Any push restarts them.

## Layout
```
snapinsight/
  deals/feed.py     feed download (CSV/gzip/zip), parsing, filters
  deals/esim.py     travel eSIM parsing, grouped by destination
  agent/            editor rules, news watcher, writer (model + fake), pipeline, auto-publish rules, job summary
  site/build.py     renders templates/ into _site/ plus sitemap, robots.txt, CNAME
content/            guides/ and posts/ (Markdown with front matter; prices only by shortcode)
snapinsight/content/ loader and shortcodes for guides and posts
config/deals.yml    feed columns and comparison pages
sample/             sample feed for --sample builds and tests
templates/, static/ HTML and CSS
tests/              pytest, no network
```
