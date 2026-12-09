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

## Things to keep right
- **Affiliate links** carry `rel="sponsored"`, and every page with one shows the disclosure note (`templates/_disclosure.html`).
- **No invented facts.** Prices, allowances and contract lengths come from the feed. Where something cannot be confirmed, the page says so.
- **Scheduled runs can start late** (GitHub delays them when busy), and schedules in a repo with no activity for 60 days get paused. Any push restarts them.

## Layout
```
snapinsight/
  deals/feed.py     feed download (CSV/gzip/zip), parsing, filters
  deals/esim.py     travel eSIM parsing, grouped by destination
  site/build.py     renders templates/ into _site/ plus sitemap, robots.txt, CNAME
content/            guides/ and posts/ (Markdown with front matter; prices only by shortcode)
snapinsight/content/ loader and shortcodes for guides and posts
config/deals.yml    feed columns and comparison pages
sample/             sample feed for --sample builds and tests
templates/, static/ HTML and CSS
tests/              pytest, no network
```
