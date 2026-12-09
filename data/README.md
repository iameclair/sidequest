# data/

Written by the daily workflow, not by hand.

- `snapshots/YYYY-MM-DD.json`: every SIM-only deal and travel eSIM price seen that day (written by `python -m snapinsight snapshot`).

The folder is committed back to `main` by `.github/workflows/site.yml`. Do not commit local test or sample snapshots here.
- `published.json`: log of pages already live, a JSON list of `{slug, title, type, published, deal_ids, event}`. The content checker uses it to block duplicate slugs and titles and repeat posts (same deal and `event` within 14 days). A page that matches its own entry (same slug, title and published date) still passes, so re-checking published content is safe. Starts as `[]`.
