Evergreen guides: one Markdown file each, with front matter. See docs/build-plan.md (phase 3).
Prices go in by shortcode, for example `{{ deal_table(network="Lebara", limit=5) }}`, never typed.

Drafts: front matter `draft: true` keeps a page out of the live build, the guides index, the sitemap and the RSS feed, but `python -m snapinsight check-content` still checks it. To preview drafts locally run `python -m snapinsight build-site --sample --include-drafts --out _preview` (never deploy that build). Provider facts (network, EU roaming, credit check and so on) go in with `{{ provider_fact(provider="Lebara Mobile", field="network") }}`, from `config/providers.yml`. HTML comments in a guide are the owner's notes: they are never shown to visitors.
