"""The writer: builds a small facts dict, asks a model for title/description/body, assembles the file.

Division of labour (this is the safety design):
  * The facts dict is built by code from stored snapshots. Only `model_input(facts)` goes to the
    model: no URLs, no links, no front matter.
  * The model returns JSON {title, description, body}. It never writes front matter or links.
  * Code assembles the Markdown: front matter (including the `facts` list the checker reads) and
    the links (affiliate "See the deal" button from the snapshot record, internal links).
  * The Phase 4 checker then reads the finished file (see pipeline.py).

Writers share one method, `write(facts, failures) -> Draft`. `ModelWriter` calls the Anthropic
Messages API; `FakeWriter` returns fixed text and is the only writer tests use.
"""

from __future__ import annotations

import html
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from types import SimpleNamespace

import yaml

from ..content.callouts import callout_problems, clean_affects
from ..deals.feed import slugify
from ..history.diff import Event
from ..history.stats import DealStats
from ..pricing.true_cost import CONFIRMED, RiseEntry, find_entry, total_contract_cost
from .config import AgentConfig
from .editor import NEWS, PRICE_ALERT, ROUNDUP, Job

AUTHOR = "SnapInsight team"
API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
MAX_TOKENS = 1500


log = logging.getLogger("snapinsight")


class ModelError(Exception):
    """The model could not be reached, refused, or ran out of its call allowance."""


class DraftError(ValueError):
    """The model's reply could not be turned into a title, description and body."""


@dataclass
class Draft:
    title: str
    description: str
    body: str
    # News only, both optional. The model may propose them; `assemble` keeps only what passes the checks.
    affects: list[str] = field(default_factory=list)
    callout: str = ""


# ---- facts ------------------------------------------------------------------------------------
def _money(x: float) -> float:
    return round(float(x), 2)


def data_text(gb) -> str:
    if not isinstance(gb, (int, float)) or gb == float("inf"):
        return "unlimited data"
    return f"{round(gb * 1000):d}MB" if gb < 1 else f"{gb:g}GB"


def plan_text(months, broadband: bool = False) -> str:
    if not isinstance(months, int) or months <= 1:
        return "rolling monthly plan with no contract" if broadband else "30-day plan"
    return f"{months}-month contract"


def speed_text(mbps) -> str:
    return f"{mbps:g}Mbps" if isinstance(mbps, (int, float)) else "speed not stated"


def _deal_entry(e: Event, stats: dict[str, DealStats], rises: dict[str, RiseEntry], today: date) -> dict:
    new, old = e.new, e.old
    broadband = e.kind == "broadband"
    entry = {
        "id": str(e.id), "name": new["name"], "merchant": new.get("merchant", ""), "network": new.get("network", ""),
        "data": data_text(new.get("data_gb")), "plan": plan_text(new.get("contract_months"), broadband),
        "price_now_per_month": _money(new["price"]), "price_before_per_month": _money(old["price"]),
        "price_before_date": e.old_date, "saving_per_month": _money(old["price"] - new["price"]),
        "percent_drop": round((old["price"] - new["price"]) / old["price"] * 100) if old["price"] else 0,
        "lowest_price_in_90_days": bool(stats.get(e.id) and stats[e.id].lowest_in_90_days),
    }
    if broadband:  # a broadband record has speeds and a technology instead of a data allowance
        entry.pop("network")
        entry.pop("data")
        entry.update({"kind": "broadband", "provider": new.get("provider", ""), "package": new.get("package", ""),
                      "technology": new.get("technology", ""), "download_speed": speed_text(new.get("download_mbps")),
                      "upload_speed": speed_text(new.get("upload_mbps"))})
        entry["data"] = f"{entry['download_speed']} download, {entry['technology']}"
    if new.get("upfront"):
        entry["upfront_cost"] = _money(new["upfront"])
    months = new.get("contract_months")
    if isinstance(months, int) and months > 1:
        deal = SimpleNamespace(price=new["price"], upfront=new.get("upfront") or 0.0, contract_months=months,
                               merchant=new.get("merchant") or new.get("provider", ""), network=new.get("network", ""))
        cost = total_contract_cost(deal, date.fromisoformat(e.new_date), find_entry(deal, rises), today)
        if cost.status == CONFIRMED and cost.total is not None:
            entry["total_over_contract"] = _money(cost.total)
            entry["extra_paid_for_price_rises"] = _money(cost.rise_extra)
    return entry


def _related_guides(networks: list[str], guides: list) -> list[dict]:
    wanted = {n.strip().casefold() for n in networks} | {f"/deals/network/{slugify(n)}/" for n in networks}
    out = []
    for g in guides:
        keys = {r.strip().casefold().rstrip("/") + ("/" if r.startswith("/") else "") for r in g.related}
        if keys & {w.rstrip("/") + ("/" if w.startswith("/") else "") for w in wanted}:
            out.append({"label": g.title, "path": f"/guides/{g.slug}/"})
    return out[:2]


def build_facts(job: Job, *, today: date, stats: dict[str, DealStats], rises: dict[str, RiseEntry],
                guides: list | None = None, provider_names: list[str] | None = None) -> dict:
    """Everything the post may say, plus (for code only) the links and the checker's fact refs."""
    facts: dict = {"post_type": job.post_type, "date": today.isoformat(), "event": job.event_name}
    if job.post_type == NEWS:
        item = job.news
        facts["news"] = {"headline": item.title, "summary": item.summary}
        # The only names the model may put in `affects`: providers and networks in the current feed and config.
        facts["allowed_providers"] = sorted(provider_names or [], key=str.casefold)
        facts["links"] = {"source": item.link}
        facts["fact_refs"] = []
        return facts
    facts["deals"] = [_deal_entry(e, stats, rises, today) for e in job.events]
    refs, internal = [], []
    for e in job.events:
        for day in (e.old_date, e.new_date):
            ref = {"deal": str(e.id), "snapshot": day}
            if e.kind != "deals":
                ref["kind"] = e.kind  # the checker reads this to look in the right list of the snapshot
            if ref not in refs:
                refs.append(ref)
    sims = [e for e in job.events if e.kind != "broadband"]
    networks = list(dict.fromkeys(e.new.get("network", "") for e in sims if e.new.get("network")))
    for n in networks:
        internal.append({"label": f"See all {n} deals", "path": f"/deals/network/{slugify(n)}/"})
    internal += _related_guides(networks, guides or [])
    providers = list(dict.fromkeys(e.new.get("provider", "") for e in job.events
                                   if e.kind == "broadband" and e.new.get("provider")))
    for p in providers:
        internal.append({"label": f"See all {p} broadband deals", "path": f"/broadband/provider/{slugify(p)}/"})
    facts["fact_refs"] = refs
    facts["links"] = {"affiliate": [{"deal": str(e.id), "merchant": e.new.get("merchant", ""), "name": e.new["name"],
                                     "url": e.new["url"]} for e in job.events if e.new.get("url")],
                      "internal": internal,
                      "related": networks + [f"/broadband/provider/{slugify(p)}/" for p in providers]}
    return facts


def model_input(facts: dict) -> dict:
    """The part of the facts the model is allowed to see: no links, no URLs, no references."""
    return {k: v for k, v in facts.items() if k not in ("links", "fact_refs")}


# ---- instructions to the model ------------------------------------------------------------------
SYSTEM_PROMPT = """You write short posts for SnapInsight, a UK site comparing SIM-only, travel eSIM and broadband deals.

Rules, all of them strict:
- Write in plain English for ordinary shoppers. Short sentences. No jargon, no hype.
- Use ONLY the facts you are given in the JSON. If something is not in the facts, do not say it.
- Every number you write (pounds, GB or MB, months, days, speeds) must appear in the facts exactly. Do not
  work out new numbers. Do not write counts of days or months (such as "for 3 days") unless that exact
  figure is in the facts. Write prices like £10.00 or £10.
- No superlatives or absolute claims: never write "cheapest", "best", "guaranteed", "always", "never",
  "lowest ever", "unbeatable", "number one", "risk-free". If `lowest_price_in_90_days` is true you may say the
  price is the lowest we have recorded in the last 90 days, and nothing stronger.
- Do not write any links, URLs, Markdown links, HTML or front matter. The site adds the links.
- Do not give financial advice or tell the reader what they must do.
- For a broadband deal (`kind` is "broadband") say what you get in the speeds and technology given. Never say or imply
  it is available where the reader lives: it depends on the exact address, so tell them to check with the provider.
- If a deal has `total_over_contract`, you may state it and say it includes the price rises written into the contract.

Reply with ONE JSON object and nothing else, in this shape (a news post may add the two optional keys the task
describes):
{"title": "...", "description": "...", "body": "..."}
`title` is under 70 characters. `description` is one sentence under 160 characters. `body` is Markdown with
2 to 4 short paragraphs (a round-up may use a short bullet list, one line per deal).
"""

POST_NOTES = {
    PRICE_ALERT: "Write a price alert about the one deal in `deals`: what changed, the old and new monthly price, "
                 "what you get (data or speed, and plan), and that prices can change at any time.",
    ROUNDUP: "Write a weekly round-up covering every deal in `deals`: one line each with the old and new monthly "
             "price and what you get, then one short closing paragraph.",
    NEWS: "Write a short news take (about 80 to 120 words) based ONLY on the headline and summary in `news`. Say "
          "what happened in your own words and what it could mean for a SIM or broadband customer, without "
          "guessing. Do not state any figure. You may quote at most one short phrase (under 15 words) from the "
          "summary in double quotes. Do not link: the site adds the link to the source. "
          "Optionally add two more keys. `affects`: a list of provider or network names the news is about, copied "
          "exactly from `allowed_providers` (leave it out, or use an empty list, if none of them is clearly "
          "affected). `callout`: one or two plain sentences on what it could mean for the reader's bill, with no "
          "figures at all: no pounds, GB, Mbps, months, days or percentages. Any name not in `allowed_providers` "
          "is discarded.",
}


def user_message(facts: dict, failures: list[str] | None = None) -> str:
    parts = [POST_NOTES[facts["post_type"]], "", "FACTS (JSON):", json.dumps(model_input(facts), indent=1, ensure_ascii=False)]
    if failures:
        parts += ["", "Your previous draft was rejected by the automatic checker for these reasons. Write the post again "
                  "and fix every one of them. Use only numbers from the facts:"] + [f"- {f}" for f in failures]
    return "\n".join(parts)


def parse_reply(text: str) -> Draft:
    """Pull {title, description, body} out of a model reply, tolerating code fences and chatter."""
    raw = (text or "").strip()
    raw = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", raw)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        raise DraftError("the model reply did not contain a JSON object")
    try:
        data = json.loads(raw[start:end + 1])
    except json.JSONDecodeError as exc:
        raise DraftError(f"the model reply was not valid JSON ({exc.msg})") from exc
    if not isinstance(data, dict):
        raise DraftError("the model reply JSON was not an object")
    fields = {}
    for key in ("title", "description", "body"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise DraftError(f"the model reply is missing a non-empty '{key}'")
        fields[key] = value.strip()
    fields["title"] = " ".join(fields["title"].split())
    affects = data.get("affects")
    if isinstance(affects, list):
        fields["affects"] = [str(a).strip() for a in affects if isinstance(a, str) and a.strip()]
    if isinstance(data.get("callout"), str):
        fields["callout"] = " ".join(data["callout"].split())
    fields["description"] = " ".join(fields["description"].split())
    return Draft(**fields)


# ---- writers ------------------------------------------------------------------------------------
class AnthropicClient:
    """Minimal client for the Anthropic Messages API, using `requests` (already a dependency)."""

    def __init__(self, api_key: str, model: str, post=None, timeout: int = 90):
        if not api_key:
            raise ModelError("ANTHROPIC_API_KEY is not set")
        self.api_key, self.model, self.timeout = api_key, model, timeout
        if post is None:
            import requests
            post = requests.post
        self._post = post

    def complete(self, system: str, user: str) -> str:
        try:
            resp = self._post(API_URL, timeout=self.timeout,
                              headers={"x-api-key": self.api_key, "anthropic-version": API_VERSION,
                                       "content-type": "application/json"},
                              json={"model": self.model, "max_tokens": MAX_TOKENS, "system": system,
                                    "messages": [{"role": "user", "content": user}]})
        except Exception as exc:
            raise ModelError(f"could not reach the Anthropic API: {type(exc).__name__}") from exc
        if resp.status_code != 200:
            try:
                detail = resp.json().get("error", {}).get("message", "")
            except Exception:
                detail = ""
            raise ModelError(f"Anthropic API returned HTTP {resp.status_code}: {detail[:200]}")
        try:
            blocks = resp.json()["content"]
            return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        except (KeyError, TypeError, ValueError) as exc:
            raise ModelError("unexpected reply shape from the Anthropic API") from exc


class ModelWriter:
    """Writes with a real model. Refuses to make more than `max_calls` calls (the spend cap)."""

    def __init__(self, client: AnthropicClient, max_calls: int):
        self.client, self.max_calls, self.calls = client, max_calls, 0

    def write(self, facts: dict, failures: list[str] | None = None) -> Draft:
        if self.calls >= self.max_calls:
            raise ModelError(f"model call limit reached ({self.max_calls} per run)")
        self.calls += 1
        return parse_reply(self.client.complete(SYSTEM_PROMPT, user_message(facts, failures)))


class FakeWriter:
    """Fixed, template-style text from the facts. For tests and `--sample`; never calls a model.

    mode "ok"            numbers all come from the facts
    mode "wrong_number"  adds a price that is not in the facts, every time
    mode "wrong_once"    adds the wrong price on the first call only (to test the retry)
    """

    def __init__(self, mode: str = "ok", news_extras: dict | None = None):
        if mode not in ("ok", "wrong_number", "wrong_once"):
            raise ValueError(f"unknown FakeWriter mode {mode!r}")
        self.mode, self.calls, self.seen_failures = mode, 0, []
        self.news_extras = news_extras or {}  # {"affects": [...], "callout": "..."} added to a news draft

    def write(self, facts: dict, failures: list[str] | None = None) -> Draft:
        self.calls += 1
        self.seen_failures.append(list(failures or []))
        bad = self.mode == "wrong_number" or (self.mode == "wrong_once" and self.calls == 1)
        slip = " Last month it cost £99.99." if bad else ""
        kind = facts["post_type"]
        if kind == NEWS:
            n = facts["news"]
            return Draft(f"News: {n['headline']}"[:70], "A short note on a recent announcement.",
                         f"A recent announcement is relevant to SIM and broadband customers. {n['summary']}".strip(),
                         affects=list(self.news_extras.get("affects") or []),
                         callout=str(self.news_extras.get("callout") or ""))
        if kind == ROUNDUP:
            lines = [f"- {d['name']}: £{d['price_before_per_month']:.2f} down to £{d['price_now_per_month']:.2f} a month."
                     for d in facts["deals"]]
            return Draft("This week's price drops", "The SIM deals that got cheaper this week.",
                         "These plans got cheaper over the last week:\n\n" + "\n".join(lines) + slip +
                         "\n\nPrices can change at any time, so check the price before you buy.")
        d = facts["deals"][0]
        if d.get("kind") == "broadband":
            return Draft(f"{d['provider']} cuts the price of {d['package']}"[:70],
                         f"{d['name']} is now £{d['price_now_per_month']:.2f} a month, down from £{d['price_before_per_month']:.2f}.",
                         f"{d['provider']} has lowered the price of {d['name']}. It now costs "
                         f"£{d['price_now_per_month']:.2f} a month, down from £{d['price_before_per_month']:.2f}. "
                         f"That is £{d['saving_per_month']:.2f} a month less.{slip}\n\n"
                         f"You get {d['download_speed']} download and {d['upload_speed']} upload over {d['technology']} "
                         f"on a {d['plan']}. Whether you can order it depends on the exact address, so check with the "
                         f"provider. Prices can change at any time.")
        return Draft(f"{d['merchant']} cuts the price of its {d['data']} SIM",
                     f"{d['name']} is now £{d['price_now_per_month']:.2f} a month, down from £{d['price_before_per_month']:.2f}.",
                     f"{d['merchant']} has lowered the price of {d['name']}. It now costs "
                     f"£{d['price_now_per_month']:.2f} a month, down from £{d['price_before_per_month']:.2f}. "
                     f"That is £{d['saving_per_month']:.2f} a month less.{slip}\n\n"
                     f"You get {d['data']} on a {d['plan']}. Prices can change at any time, so check the price before you buy.")


# ---- assembling the file --------------------------------------------------------------------------
def make_slug(job: Job, facts: dict, today: date) -> str:
    if job.post_type == PRICE_ALERT:
        return f"{slugify(facts['deals'][0]['name'])}-price-drop-{today.isoformat()}"[:90].strip("-")
    if job.post_type == ROUNDUP:
        return f"weekly-roundup-{today.isoformat()}"
    return f"{slugify(job.news.title)[:60].strip('-')}-{today.isoformat()}"


def _links_block(facts: dict, post_type: str) -> str:
    links = facts.get("links", {})
    out: list[str] = []
    if post_type == NEWS:
        return f"Source: [{facts['news']['headline']}]({links['source']})"
    aff = links.get("affiliate", [])
    if post_type == PRICE_ALERT and aff:
        out.append(_cta(aff[0], f"See the deal at {aff[0]['merchant'] or 'the provider'}"))
    elif aff:
        out.append("\n\n".join(_cta(a, f"See the deal: {a['name']}") for a in aff))
    internal = links.get("internal", [])
    if internal:
        out.append(" ".join(f"[{i['label']}]({i['path']})." for i in internal))
    return "\n\n".join(out)


def _cta(a: dict, text: str) -> str:
    """The affiliate button as raw HTML so it carries rel="sponsored"; the site build drops it from expired alerts."""
    return (f'<p class="deal-cta"><a href="{html.escape(a["url"], quote=True)}" rel="sponsored nofollow noopener" '
            f'target="_blank">{html.escape(text)}</a></p>')


class _PlainDumper(yaml.SafeDumper):
    def ignore_aliases(self, data) -> bool:  # write the date twice, not as an anchor and alias
        return True


def news_impact(draft: Draft, facts: dict) -> tuple[list[str], str]:
    """The `affects` and `callout` to publish: only names from the supplied list, and only a callout with no
    figures. Anything else the model proposed is dropped (and logged). A callout with no valid name is dropped."""
    known = {n.strip().casefold(): n for n in facts.get("allowed_providers") or []}
    affects, dropped = clean_affects(draft.affects, known)
    if dropped:
        log.warning("Dropped affects names that are not in the supplied list: %s", ", ".join(dropped))
    callout = " ".join((draft.callout or "").split())
    if not callout:
        return [], ""
    problems = callout_problems(callout)
    if problems or not affects:
        log.warning("Dropped the proposed callout: %s", "; ".join(problems) or "no valid affects name")
        return [], ""
    return affects, callout


def assemble(job: Job, draft: Draft, facts: dict, today: date, cfg: AgentConfig) -> tuple[str, str]:
    """Return (slug, markdown file text). Front matter and links come from code, not the model."""
    slug = make_slug(job, facts, today)
    meta: dict = {"title": draft.title, "slug": slug, "description": draft.description, "type": job.post_type,
                  "event": job.event_name, "published": today, "updated": today}
    if job.post_type == PRICE_ALERT:
        meta["expires"] = today + timedelta(days=cfg.price_alert_days)
    meta["author"] = AUTHOR
    if job.post_type == NEWS:
        affects, callout = news_impact(draft, facts)
        if affects:
            meta["affects"] = affects
            meta["callout"] = callout
        meta["source_url"] = facts["links"]["source"]
    else:
        meta["related"] = facts["links"]["related"]
        meta["facts"] = [dict(ref) for ref in facts["fact_refs"]]
    front = yaml.dump(meta, Dumper=_PlainDumper, sort_keys=False, allow_unicode=True, default_flow_style=False, width=1000)
    body = draft.body.strip()
    links = _links_block(facts, job.post_type)
    return slug, f"---\n{front}---\n{body}\n\n{links}\n"
