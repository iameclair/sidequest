# SnapInsight data snapshots

Two side businesses on **snapinsight.co.uk**, run entirely by GitHub Actions:

1. **New company leads** (`/leads/`): every Monday, a CSV of the past week's new UK companies (sector, address, postcode area) is emailed to paying Stripe subscribers. The public page shows that week's numbers and a few sample rows.
2. **SIM-only deals** (`/deals/`): every night, the affiliate product feed is downloaded and the comparison pages are rebuilt. You earn a commission when visitors sign up through a "See deal" link.

No servers. The website is static (GitHub Pages), subscriber files sit in a private bucket, and each subscriber gets a download link that expires after 7 days.

```
Daily 05:17  ─► site.yml          Companies House + affiliate feed ─► build pages ─► GitHub Pages
Monday 06:23 ─► leads-weekly.yml  Companies House ─► CSV ─► private bucket ─► email each subscriber
On push      ─► tests.yml         pytest + sample-data site build
```

## Try it locally (no keys needed)

```bash
pip install -r requirements.txt pytest
pytest -q
python -m snapinsight build-site --sample --out _site
python -m http.server 8000 -d _site        # open http://localhost:8000
python -m snapinsight export-leads --sample  # writes out/snapinsight-new-companies-<week>.csv
```

The sample data uses made-up companies and networks. `--sample` is for local testing only; the live workflows never use it.

## Setup checklist

### 1. Repo and domain (about 15 minutes)
1. Create a **public** repo (GitHub Pages on a free plan needs a public repo; secrets stay private) and push this folder.
2. Repo **Settings → Pages → Source: GitHub Actions**.
3. At your domain registrar, point snapinsight.co.uk at GitHub Pages:
   - four `A` records for `@`: `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`
   - a `CNAME` record for `www` → `<your-github-username>.github.io`
4. Settings → Pages → Custom domain: `snapinsight.co.uk`, then tick **Enforce HTTPS** once the certificate is issued. (The build writes the `CNAME` file for you.)

### 2. Companies House key (5 minutes, free)
Register at developer.company-information.service.gov.uk, create an application and a **REST API key**. Add it as the secret `COMPANIES_HOUSE_API_KEY`.

That's enough for the leads preview page to go live.

### 3. Taking payments: Stripe
1. Create a Stripe account. If you're offered **Managed Payments** (Stripe acting as merchant of record, handling VAT for you), turn it on; otherwise ordinary Stripe works too.
2. Product catalogue → add a product, e.g. "UK new company leads – weekly CSV", with a **recurring** price (e.g. £19/month). Copy the price ID (starts `price_`).
3. Create a **Payment Link** for that price. Add the link as the repo **variable** `LEADS_CHECKOUT_URL`, and set `LEADS_PRICE` to match (e.g. `£19/month`).
4. Developers → API keys → create a **restricted key** with *read* access to Subscriptions and Customers only. Add it as the secret `STRIPE_SECRET_KEY`, and the price ID as the secret `STRIPE_PRICE_IDS` (comma-separate several prices, e.g. monthly and yearly).
5. Settings → Billing → Customer portal: switch it on so subscribers can cancel or change their card themselves.

### 4. Private file storage
Cloudflare R2 (free up to 10GB) or AWS S3. Create a **private** bucket and an access key limited to that bucket, then add the secrets:
- `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`
- R2 only: `S3_ENDPOINT` = `https://<account-id>.r2.cloudflarestorage.com`, `S3_REGION` = `auto`
- AWS only: leave `S3_ENDPOINT` blank and set `S3_REGION` (e.g. `eu-west-2`)

Add a lifecycle rule to delete objects after 30 days.

### 5. Sending email
Any SMTP provider (Resend, Postmark, Brevo, Amazon SES). Verify snapinsight.co.uk with them (SPF/DKIM records) so mail doesn't land in spam. Secrets: `SMTP_HOST`, `SMTP_PORT` (587, or 465 for SSL), `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` (e.g. `SnapInsight <leads@snapinsight.co.uk>`).

**Test it:** Actions → "Send weekly leads to subscribers" → Run workflow with *dry run* ticked. It builds the real file and attaches it to the run without emailing anyone. Then subscribe yourself in Stripe test mode (test key and test payment link) and run it for real.

### 6. Deals feed (once an affiliate network approves you)
1. Apply to **Awin** (and/or other networks), then apply to the mobile network programmes you want to list.
2. In Awin, create a product feed for the approved programmes (CSV, gzip is fine) and copy the download URL. Add it as the secret `DEALS_FEED_URL`.
3. Open the feed and check its first line against `config/deals.yml → columns`. If your feed has dedicated columns for data allowance or contract length, put their names there; otherwise they're read from the product name.
4. Add or edit comparison pages in `config/deals.yml → pages`. Each one becomes a page targeting a search people actually type.

Until `DEALS_FEED_URL` is set, `/deals/` shows a buying guide, so the site never shows made-up deals.

**Travel eSIMs** (e.g. Simbye) can come through the same feed. Anything from an advertiser listed under `travel_esim.merchants` in `config/deals.yml`, or with "travel esim" in its name, is kept out of the SIM-only tables and shown at `/travel-esim/` instead: one page per destination, cheapest first, with price per GB. Until the feed has any, `/travel-esim/` shows a guide to travel eSIMs. Add new eSIM advertisers to `travel_esim.merchants` when you join them.

### Optional variables
`SITE_DOMAIN` (default `snapinsight.co.uk`), `CONTACT_EMAIL` (default `hello@<domain>`).

## Things to keep right
- **Affiliate links** are labelled (`rel="sponsored"` plus a "How we make money" note on every deals page), as the ASA/CAP rules on ad disclosure require.
- **Company data** is reused under the Open Government Licence; the attribution is in the footer and in every email. Buyers who use the list for marketing must follow UK GDPR/PECR, which the privacy page says.
- **GitHub Actions terms:** rebuilding and publishing the site is standard use. The weekly delivery job is lighter use; if it grows, move it to a scheduled AWS Lambda or similar. The code doesn't need changing, just run `python -m snapinsight send-leads` there.
- **Scheduled runs can start late** (GitHub delays them when busy), and schedules in a repo with no activity for 60 days get paused. Any push restarts them.

## Layout
```
snapinsight/
  leads/companies_house.py  API client (paging + retry on rate limits)
  leads/export.py           clean records, CSV, weekly summary, preview sample
  leads/sic.py, postcodes.py industry sector + postcode area names
  leads/delivery.py         Stripe subscribers, bucket upload, email
  deals/feed.py             feed download (CSV/gzip/zip), parsing, filters
  site/build.py             renders templates/ into _site/ + sitemap, CNAME
config/deals.yml            feed columns + comparison pages
templates/, static/         HTML and CSS
```
