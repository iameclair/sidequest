"""Auto-publish controls: what may merge without a person, the kill switch, deal-expiry updates.

Three things live here, all plain code with no AI and no network:

* `is_auto_publish_eligible`: the ONE place that decides whether a post type may ever merge by
  itself. The list of eligible types is written in this file, not in config, so a typo or a
  careless edit of config/agent.yml cannot switch on auto-publish for a review or a news post.
* `agent_paused`: the kill switch (environment variable AGENT_PAUSED).
* `expire_deal_post`: the deal-expiry update (front matter only, so no model is involved).
"""

from __future__ import annotations

import logging
import os
import re
from datetime import date, timedelta
from typing import Mapping

from .config import AgentConfig

log = logging.getLogger("snapinsight")

PRICE_ALERT = "price_alert"
DEAL_EXPIRY = "deal_expiry"  # the post type of an expiry update's pull request

# HARD RULE. Only these two may ever merge without a person. Everything else (review,
# comparison, news, guide, roundup, and any type added later) always waits for a human.
# Changing this list is a code change that needs review; config cannot widen it.
AUTO_PUBLISH_ALLOWED: frozenset[str] = frozenset({PRICE_ALERT, DEAL_EXPIRY})


def is_auto_publish_eligible(post_type: str | None, cfg: AgentConfig) -> bool:
    """True only if the type is on the hard-coded allowed list AND config switches it on.

    If config switches on a type that is not allowed, a warning is logged and the answer is False.
    """
    if not post_type:
        return False
    switched_on = bool(cfg.auto_publish.get(post_type, False))
    if post_type not in AUTO_PUBLISH_ALLOWED:
        if switched_on:
            log.warning("config/agent.yml sets auto_publish.%s to true, but %s posts can never be auto-published. "
                        "Ignoring it: this one always needs a person.", post_type, post_type)
        return False
    return switched_on


def warn_about_ineligible_switches(cfg: AgentConfig) -> None:
    """Log a warning for every disallowed type that config switches on (run once at start-up)."""
    for post_type in sorted(cfg.auto_publish):
        is_auto_publish_eligible(post_type, cfg)


# ---- kill switch -----------------------------------------------------------------------------
_TRUE = {"true", "1", "yes", "on"}


def agent_paused(environ: Mapping[str, str] | None = None) -> bool:
    """True when the AGENT_PAUSED environment variable is set to true (also 1, yes, on)."""
    value = (environ if environ is not None else os.environ).get("AGENT_PAUSED", "")
    return value.strip().lower() in _TRUE


# ---- deal-expiry update ------------------------------------------------------------------------
_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---[ \t]*(?:\r?\n|\Z))(.*)\Z", re.S)


class ExpiryError(ValueError):
    """The post cannot be turned into an expiry update."""


def _set_line(front: str, key: str, value: str) -> str:
    pattern = re.compile(rf"^{key}:.*$", re.M)
    if pattern.search(front):
        return pattern.sub(f"{key}: {value}", front, count=1)
    return f"{front}\n{key}: {value}"


def expire_deal_post(text: str, today: date) -> str:
    """Return the post's Markdown with `expires` set to yesterday and `updated` set to today.

    The site treats a post as ended once `expires` is before the build date, so yesterday makes
    the "This deal has ended" banner (and the dropped buy button, see templates/article.html)
    appear in today's build. `expires` never goes before `published`, which the checker requires.
    Only those two front matter lines change; the body is untouched.
    """
    m = _FRONT.match(text.lstrip("﻿"))
    if not m:
        raise ExpiryError("the post has no front matter")
    head, front, tail, body = m.groups()
    if not re.search(r"^type:\s*price_alert\s*$", front, re.M):
        raise ExpiryError("only a price_alert can be expired")
    ended = today - timedelta(days=1)
    pub = re.search(r"^published:\s*['\"]?(\d{4}-\d{2}-\d{2})", front, re.M)
    if pub and date.fromisoformat(pub.group(1)) > ended:
        ended = date.fromisoformat(pub.group(1))
    front = _set_line(_set_line(front, "expires", ended.isoformat()), "updated", today.isoformat())
    return f"{head}{front}{tail}{body}"
