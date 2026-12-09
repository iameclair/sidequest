"""Live-data shortcodes, so guides never contain typed-in prices.

    {{ deal_table(network="Lebara", limit=5) }}
    {{ cheapest(network="Lyca Mobile") }}
    {{ esim_table(destination="Spain") }}
    {{ provider_fact(provider="Lebara Mobile", field="network") }}

They are swapped for placeholder tokens before Markdown runs, then replaced
with the rendered tables afterwards, so Markdown never mangles table HTML.
"""

from __future__ import annotations

import ast
import re
from datetime import date, datetime, timezone

from markupsafe import Markup, escape

from ..deals.esim import TravelEsim
from ..deals.feed import Deal
from .loader import ContentError
from .providers import FIELDS, Provider, confirmed_fact

_CALL_RE = re.compile(r"\{\{\s*([A-Za-z_]\w*)\s*\((.*?)\)\s*\}\}", re.S)
_ALLOWED = {"deal_table": {"network", "limit"}, "cheapest": {"network"},
            "esim_table": {"destination", "limit"}, "provider_fact": {"provider", "field"}}
NOT_CONFIRMED_HTML = ('<span class="provider-fact not-confirmed">Not confirmed yet \u2014 see '
                      '<a href="/how-we-check-prices/">how we check facts</a></span>')
NO_DEALS = "No live deals to show right now. Check back soon, as we refresh prices every day."


def _parse_args(name: str, raw: str, source: str) -> dict:
    try:
        call = ast.parse(f"f({raw})", mode="eval").body
        if call.args:
            raise ValueError("use name=value arguments")
        kwargs = {k.arg: ast.literal_eval(k.value) for k in call.keywords}
    except (SyntaxError, ValueError) as exc:
        raise ContentError(f"{source}: bad arguments in {{{{ {name}(...) }}}}: {exc}") from exc
    extra = set(kwargs) - _ALLOWED[name]
    if extra:
        raise ContentError(f"{source}: {name}() has no argument {', '.join(sorted(extra))}")
    if name == "provider_fact":
        for key in ("provider", "field"):
            if not (isinstance(kwargs.get(key), str) and kwargs[key].strip()):
                raise ContentError(f'{source}: provider_fact() needs {key}="..."')
        if kwargs["field"] not in FIELDS:
            raise ContentError(f"{source}: provider_fact() field must be one of {', '.join(FIELDS)}, "
                               f"got {kwargs['field']!r}")
    if "limit" in kwargs and not (isinstance(kwargs["limit"], int) and kwargs["limit"] > 0):
        raise ContentError(f"{source}: limit must be a whole number above zero")
    return kwargs


class ShortcodeRenderer:
    """Renders shortcodes with the site's own table partials from one day's feed."""

    def __init__(self, env, deals: list[Deal] | None, esims: list[TravelEsim] | None,
                 providers: dict[str, Provider] | None = None, today: date | None = None):
        self.env = env
        self.deals = deals or []
        self.esims = esims or []
        self.providers = providers or {}
        self.today = today or datetime.now(timezone.utc).date()

    # -- public ---------------------------------------------------------
    def expand(self, text: str, source: str, *, no_links: bool = False) -> tuple[str, dict[str, str]]:
        """Replace shortcodes with tokens; return the new text and token -> HTML."""
        found: dict[str, str] = {}

        def swap(m: re.Match) -> str:
            name = m.group(1)
            if name not in _ALLOWED:
                raise ContentError(f"{source}: unknown shortcode {name}()")
            kwargs = _parse_args(name, m.group(2), source)
            token = f"SNAPSHORTCODE{len(found)}END"
            found[token] = getattr(self, name)(no_links=no_links, **kwargs)
            return token

        return _CALL_RE.sub(swap, text), found

    @staticmethod
    def restore(html: str, found: dict[str, str]) -> str:
        for token, block in found.items():
            html = re.sub(rf"<p>\s*{token}\s*</p>", lambda _: block, html)
            html = html.replace(token, block)
        return html

    # -- shortcodes -----------------------------------------------------
    @staticmethod
    def _same(a: str, b: str) -> bool:
        return a.strip().casefold() == b.strip().casefold()

    def _matching(self, network: str | None) -> list[Deal]:
        deals = self.deals
        if network:
            deals = [d for d in deals if self._same(d.network, network) or self._same(d.merchant, network)]
        return sorted(deals, key=lambda d: d.price)

    def _empty(self) -> str:
        return f'<p class="muted no-deals">{NO_DEALS}</p>'

    def _render(self, template: str, **ctx) -> str:
        return str(Markup(self.env.get_template(template).render(**ctx)))

    def deal_table(self, *, network: str | None = None, limit: int | None = None, no_links: bool = False) -> str:
        deals = self._matching(network)[:limit]
        if not deals:
            return self._empty()
        return self._render("_deal_table.html", deals=deals, no_links=no_links)

    def cheapest(self, *, network: str | None = None, no_links: bool = False) -> str:
        deals = self._matching(network)
        if not deals:
            return self._empty()
        return self._render("_cheapest.html", deal=deals[0], no_links=no_links)

    def esim_table(self, *, destination: str | None = None, limit: int | None = None,
                   no_links: bool = False) -> str:
        esims = [e for e in self.esims if not destination or self._same(e.destination, destination)]
        esims = sorted(esims, key=lambda e: e.price)[:limit]
        if not esims:
            return self._empty()
        return self._render("_esim_table.html", esims=esims, show_destination=not destination,
                            no_links=no_links)

    def provider_fact(self, *, provider: str, field: str, no_links: bool = False) -> str:
        """A provider fact with a small source link, or a plain "not confirmed" note. Never fails."""
        fact = confirmed_fact(self.providers, provider, field, self.today)
        if fact is None:
            return NOT_CONFIRMED_HTML
        return (f'<span class="provider-fact">{escape(fact.value)} <small class="fact-source">'
                f'(<a href="{escape(fact.source_url)}" rel="noopener">Source, checked '
                f'{fact.checked_on.strftime("%-d %B %Y")}</a>)</small></span>')
