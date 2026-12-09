Dated posts (price alerts, round-ups, news, reviews, comparisons), published under /news/.
A `price_alert` needs an `expires` date. See docs/build-plan.md (phase 3).

Checked by `python -m snapinsight check-content` (see config/agent.yml). Extra front matter: `facts` (list of `{deal, snapshot}`; required for price_alert, roundup, review, comparison), `event` (e.g. `price_drop`; required for price_alert), `source_url` (required for news).
