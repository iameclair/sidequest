# data/

Written by the daily workflow, not by hand.

- `snapshots/YYYY-MM-DD.json`: every SIM-only deal and travel eSIM price seen that day (written by `python -m snapinsight snapshot`).

The folder is committed back to `main` by `.github/workflows/site.yml`. Do not commit local test or sample snapshots here.
