"""The editor: plain rules, no AI. Decides whether today needs a post, and which one.

It returns at most ONE job:
  new_post      price_alert (one notable price drop), roundup (Mondays) or news
  refresh_page  a published price alert whose deal has since gone up or been removed
  nothing       a quiet day, a cap was reached, or everything notable was already covered

Order of preference: caps, then Monday round-up, then price alert, then news, then refresh.

What is "notable"? A price drop on a SIM-only deal or a broadband deal that is at least `drop_min_gbp` pounds or
`drop_min_percent` per cent of the old price, or that makes today's price the lowest in 90 days
(any size). Travel eSIMs, new deals and removed deals never start a post by themselves.
A broadband drop becomes a `price_alert` exactly like a SIM drop (broadband entries come from the
hand-kept config/broadband.yml, so a drop means the owner updated a price).

The score picks the single most notable drop:
    score = 1000 if it is the lowest price in 90 days, else 0
          + the percentage drop (0 to 100)
          + the pounds dropped divided by 1000 (only breaks ties between equal percentages)
Ties after that go to the lowest deal id, so the choice is stable from run to run.

The published log (data/published.json) decides repeats: a deal with a post that used the same
`event` fewer than `repeat_window_days` days ago is skipped, so a deal never gets two alerts in a
fortnight. Caps count log entries by their `published` date.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from ..history.diff import PRICE_DROP, PRICE_RISE, REMOVED_DEAL, Event
from ..history.stats import DealStats
from .config import AgentConfig
from .news import NewsItem

NEW_POST, REFRESH_PAGE, NOTHING = "new_post", "refresh_page", "nothing"
PRICE_ALERT, ROUNDUP, NEWS = "price_alert", "roundup", "news"
ROUNDUP_EVENT = "weekly_roundup"  # the `event` front matter of a round-up
ROUNDUP_MAX_DEALS = 3
ROUNDUP_MIN_DEALS = 2
LOWEST_90_BONUS = 1000.0
ALERT_KINDS = ("deals", "broadband")  # kinds of snapshot item whose price drops can start a price alert


@dataclass
class Job:
    action: str
    reason: str
    post_type: str | None = None
    event_name: str | None = None  # the `event` written to front matter
    events: list[Event] = field(default_factory=list)
    news: NewsItem | None = None
    page_slug: str | None = None  # refresh_page: the post to refresh
    capped: bool = False  # nothing, because a posting cap was reached (shown as "skipped" in the summary)

    def to_dict(self, brief: bool = False) -> dict:
        """`brief` leaves out the full old and new records (the facts file has what matters)."""
        events = [e.to_dict() for e in self.events]
        if brief:
            events = [{k: v for k, v in e.items() if k not in ("old", "new")} for e in events]
        return {"action": self.action, "reason": self.reason, "post_type": self.post_type,
                "event": self.event_name, "events": events,
                "news": self.news.to_dict() if self.news else None, "page_slug": self.page_slug,
                "capped": self.capped}


def _day(value) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def drop_size(e: Event) -> tuple[float, float]:
    """(pounds dropped, per cent dropped)."""
    gbp = round((e.old_price or 0) - (e.new_price or 0), 2)
    pct = gbp / e.old_price * 100 if e.old_price else 0.0
    return gbp, pct


def is_notable(e: Event, stats: dict[str, DealStats], cfg: AgentConfig) -> bool:
    if e.type != PRICE_DROP or e.kind not in ALERT_KINDS:
        return False
    s = stats.get(e.id)
    if s is not None and s.lowest_in_90_days:
        return True
    gbp, pct = drop_size(e)
    return gbp >= cfg.drop_min_gbp or pct >= cfg.drop_min_percent


def score(e: Event, stats: dict[str, DealStats]) -> float:
    gbp, pct = drop_size(e)
    s = stats.get(e.id)
    return (LOWEST_90_BONUS if s is not None and s.lowest_in_90_days else 0.0) + pct + gbp / 1000


def rank(events: list[Event], stats: dict[str, DealStats]) -> list[Event]:
    return sorted(events, key=lambda e: (-score(e, stats), str(e.id)))


def _recent(published: list[dict], today: date, days: int):
    for entry in published:
        d = _day(entry.get("published"))
        if d is not None and timedelta(0) <= today - d < timedelta(days=days):
            yield entry


def _repeated(deal_id: str, event_name: str, published: list[dict], today: date, window: int) -> bool:
    return any(entry.get("event") == event_name and str(deal_id) in {str(i) for i in entry.get("deal_ids") or []}
               for entry in _recent(published, today, window))


def choose_job(*, today: date, events: list[Event], stats: dict[str, DealStats], published: list[dict],
               cfg: AgentConfig, week_events: list[Event] | None = None,
               news_items: list[NewsItem] | None = None) -> Job:
    posted_today = sum(1 for _ in _recent(published, today, 1))
    if posted_today >= cfg.max_posts_per_day:
        return Job(NOTHING, f"daily cap reached ({posted_today} of {cfg.max_posts_per_day} posts today)", capped=True)
    posted_week = sum(1 for _ in _recent(published, today, 7))
    if posted_week >= cfg.max_posts_per_week:
        return Job(NOTHING, f"weekly cap reached ({posted_week} of {cfg.max_posts_per_week} posts in 7 days)", capped=True)

    def fresh(evts: list[Event], event_name: str) -> list[Event]:
        return [e for e in rank([e for e in evts if is_notable(e, stats, cfg)], stats)
                if not _repeated(e.id, event_name, published, today, cfg.repeat_window_days)]

    if today.weekday() == cfg.roundup_weekday and not any(
            e.get("type") == ROUNDUP for e in _recent(published, today, 6)):
        week = fresh(week_events or [], ROUNDUP_EVENT)
        if len(week) >= ROUNDUP_MIN_DEALS:
            return Job(NEW_POST, f"weekly round-up: {len(week)} notable price drops in the last 7 days",
                       ROUNDUP, ROUNDUP_EVENT, week[:ROUNDUP_MAX_DEALS])

    drops = fresh(events, PRICE_DROP)
    if drops:
        best = drops[0]
        gbp, pct = drop_size(best)
        why = "lowest price in 90 days" if stats.get(best.id) and stats[best.id].lowest_in_90_days \
            else f"drop of {gbp:.2f} pounds ({pct:.0f}%)"
        return Job(NEW_POST, f"most notable of {len(drops)} drops: {best.name}, {why}", PRICE_ALERT, PRICE_DROP, [best])

    if news_items:
        item = news_items[0]
        return Job(NEW_POST, f"news item matched the keywords: {item.title}", NEWS, "news", news=item)

    changed = {e.id for e in events if e.type in (PRICE_RISE, REMOVED_DEAL)}
    for entry in sorted(published, key=lambda e: str(e.get("published")), reverse=True):
        d = _day(entry.get("published"))
        if entry.get("expired"):
            continue  # already ended by an expiry update (the `expired` date in data/published.json)
        if (entry.get("type") == PRICE_ALERT and d and (today - d).days < cfg.price_alert_days
                and changed & {str(i) for i in entry.get("deal_ids") or []}):
            return Job(REFRESH_PAGE, "the deal in this price alert has gone up or been removed",
                       page_slug=entry.get("slug"))

    return Job(NOTHING, "no notable price change, news or calendar trigger today")
