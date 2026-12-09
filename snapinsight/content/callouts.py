"""News "What this means for your bill" callouts.

A news post may carry two optional front matter fields:

    affects: [Bluebird, Wanderly]     provider or network names the news is about
    callout: One or two plain sentences on what the news could mean for a customer.

Deal pages for those providers show the callout (see `callouts_for`). The text is written by a person
or by the agent, and a computer cannot tell whether a figure in it is true, so `callout_problems`
forbids every figure outright: no pounds, GB, MB, Mbps, months, days or percentages. The checker
applies it to every news post, and the agent drops a proposed callout that fails it.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from .facts import find_numbers
from .loader import Page

DEFAULT_CALLOUT_DAYS = 90  # config/agent.yml `callout_days`
MAX_CALLOUTS = 2  # at most this many callouts on one page, newest first
CALLOUT_MAX_SENTENCES = 2
CALLOUT_MAX_CHARS = 280

_PERCENT = re.compile(r"\d\s*(?:%|per\s*cent\b)", re.I)
_MARKUP = re.compile(r"https?://|www\.|<[a-z/!]|\]\(", re.I)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def callout_problems(text: str) -> list[str]:
    """Why this callout may not be used (an empty list means it is fine)."""
    text = (text or "").strip()
    if not text:
        return ["the callout is empty"]
    problems = []
    figures = [written.strip() for _, written, _ in find_numbers(text)]
    if "£" in text:
        figures.append("£")
    figures += [m.group(0).strip() for m in _PERCENT.finditer(text)]
    if figures:
        problems.append("a callout may not contain figures (prices, data, speeds, lengths, percentages), found "
                        + ", ".join(repr(f) for f in dict.fromkeys(figures)))
    if len([s for s in _SENTENCE_SPLIT.split(text) if s.strip()]) > CALLOUT_MAX_SENTENCES:
        problems.append(f"a callout is at most {CALLOUT_MAX_SENTENCES} sentences")
    if len(text) > CALLOUT_MAX_CHARS:
        problems.append(f"a callout is at most {CALLOUT_MAX_CHARS} characters, this one is {len(text)}")
    if _MARKUP.search(text):
        problems.append("a callout is plain text: no links or HTML")
    return problems


def clean_affects(entries, known: dict[str, str]) -> tuple[list[str], list[str]]:
    """Split `entries` into (known names, in the spelling of `known`; dropped entries). No duplicates."""
    kept: list[str] = []
    dropped: list[str] = []
    for entry in entries or []:
        key = str(entry).strip().casefold()
        if key in known:
            if known[key] not in kept:
                kept.append(known[key])
        else:
            dropped.append(str(entry))
    return kept, dropped


def callouts_for(posts: list[Page], names: set[str] | list[str], today: date, days: int = DEFAULT_CALLOUT_DAYS,
                 limit: int = MAX_CALLOUTS) -> list[Page]:
    """The news posts whose callout belongs on a page about `names` (providers or networks).

    Only live news posts count: not drafts, not dated in the future, not older than `days`, and not past
    an `expires` date. Newest first, at most `limit`.
    """
    wanted = {str(n).strip().casefold() for n in names if str(n or "").strip()}
    if not wanted:
        return []
    oldest = today - timedelta(days=days)
    found = [p for p in posts
             if p.type == "news" and not p.draft and p.callout.strip() and p.affects
             and wanted & {a.strip().casefold() for a in p.affects}
             and oldest <= p.published <= today
             and (p.expires is None or p.expires >= today)]
    found.sort(key=lambda p: (p.published, p.updated, p.slug), reverse=True)
    return found[:limit]
