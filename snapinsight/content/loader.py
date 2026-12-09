"""Load guides and posts from Markdown files with YAML front matter.

Layout: <root>/guides/*.md are evergreen guides (served at /guides/<slug>/);
<root>/posts/*.md are dated posts of every type (served at /news/<slug>/).

Front matter keys: title, slug, description, type, published, updated, author,
targets_search, expires (required for price_alert), facts (a list of
{deal, snapshot, kind?}; the content checker reads it, this loader only passes it through),
event (what happened, e.g. price_drop; the checker uses it to stop repeat posts; required for
price_alert), source_url (required for news), draft (true = not built or listed on the live site,
but still checked by check-content; `build-site --include-drafts` shows it for local preview), related (deal page paths such as
/deals/network/lebara/, or network names).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import yaml

ALL_TYPES = {"guide", "price_alert", "roundup", "news", "review", "comparison"}
DEFAULT_AUTHOR = "SnapInsight team"
TYPE_LABELS = {"guide": "Guide", "price_alert": "Price alert", "roundup": "Round-up",
               "news": "News", "review": "Review", "comparison": "Comparison"}

_FRONT_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.S)
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class ContentError(ValueError):
    """A content file is malformed. The message names the file and the problem."""


@dataclass
class Page:
    kind: str  # "guide" or "post"
    title: str
    slug: str
    description: str
    type: str
    published: date
    updated: date
    author: str
    body: str
    targets_search: str = ""
    expires: date | None = None
    facts: list = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    source: str = ""
    event: str = ""
    source_url: str = ""
    draft: bool = False
    affects: list[str] = field(default_factory=list)
    callout: str = ""

    @property
    def path(self) -> str:
        return f"{'guides' if self.kind == 'guide' else 'news'}/{self.slug}/"

    @property
    def type_label(self) -> str:
        return TYPE_LABELS.get(self.type, self.type.replace("_", " ").capitalize())

    def is_expired(self, today: date) -> bool:
        return self.type == "price_alert" and self.expires is not None and self.expires < today


@dataclass
class ContentSet:
    guides: list[Page] = field(default_factory=list)
    posts: list[Page] = field(default_factory=list)

    @property
    def pages(self) -> list[Page]:
        return self.guides + self.posts


def split_front_matter(text: str, source: str = "") -> tuple[dict, str]:
    m = _FRONT_RE.match(text.lstrip("﻿"))
    if not m:
        raise ContentError(f"{source}: file must start with front matter between --- lines")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as exc:
        raise ContentError(f"{source}: front matter is not valid YAML ({exc})") from exc
    if not isinstance(meta, dict):
        raise ContentError(f"{source}: front matter must be a list of key: value lines")
    return meta, m.group(2)


def _as_date(value, key: str, source: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ContentError(f"{source}: '{key}' must be a date like 2026-12-09, got {value!r}") from exc


def load_page(path: Path, kind: str) -> Page:
    source = str(path)
    meta, body = split_front_matter(path.read_text(encoding="utf-8"), source)
    for key in ("title", "description", "type", "published"):
        if not meta.get(key):
            raise ContentError(f"{source}: front matter is missing '{key}'")
    ptype = str(meta["type"])
    if ptype not in ALL_TYPES:
        raise ContentError(f"{source}: type must be one of {', '.join(sorted(ALL_TYPES))}, got {ptype!r}")
    if kind == "guide" and ptype in {"price_alert", "news"}:
        raise ContentError(f"{source}: a {ptype} belongs in content/posts/, not content/guides/")
    slug = str(meta.get("slug") or path.stem)
    if not _SLUG_RE.match(slug):
        raise ContentError(f"{source}: slug must be lowercase words joined by hyphens, got {slug!r}")
    published = _as_date(meta["published"], "published", source)
    updated = _as_date(meta.get("updated") or published, "updated", source)
    if updated < published:
        raise ContentError(f"{source}: 'updated' is earlier than 'published'")
    expires = _as_date(meta["expires"], "expires", source) if meta.get("expires") else None
    if ptype == "price_alert" and expires is None:
        raise ContentError(f"{source}: a price_alert needs an 'expires' date")
    facts = meta.get("facts") or []
    if not isinstance(facts, list):
        raise ContentError(f"{source}: 'facts' must be a list")
    draft = meta.get("draft", False)
    if not isinstance(draft, bool):
        raise ContentError(f"{source}: 'draft' must be true or false, got {draft!r}")
    related = meta.get("related") or []
    if isinstance(related, str):
        related = [related]
    affects = meta.get("affects") or []
    if isinstance(affects, str):
        affects = [affects]
    if not isinstance(affects, list) or not all(isinstance(a, str) and a.strip() for a in affects):
        raise ContentError(f"{source}: 'affects' must be a list of provider or network names")
    callout = meta.get("callout") or ""
    if not isinstance(callout, str):
        raise ContentError(f"{source}: 'callout' must be text")
    return Page(kind=kind, title=str(meta["title"]), slug=slug, description=str(meta["description"]),
                type=ptype, published=published, updated=updated,
                author=str(meta.get("author") or DEFAULT_AUTHOR),
                body=body.strip() + "\n", targets_search=str(meta.get("targets_search") or ""),
                expires=expires, facts=facts, related=[str(r) for r in related], source=source,
                event=str(meta.get("event") or ""), source_url=str(meta.get("source_url") or ""),
                draft=draft, affects=[a.strip() for a in affects], callout=" ".join(callout.split()))


def load_content(root: Path | list[Path], include_drafts: bool = False) -> ContentSet:
    """Read every guide and post under `root` (one folder, or a list of folders).

    A missing folder means no content. Pages with `draft: true` are loaded and checked for
    problems, but only kept in the result when `include_drafts` is true (local preview only).
    """
    roots = root if isinstance(root, (list, tuple)) else [root]
    everything = ContentSet()
    for one in roots:
        for kind, sub, bucket in (("guide", "guides", everything.guides), ("post", "posts", everything.posts)):
            folder = Path(one) / sub
            if folder.is_dir():
                bucket.extend(load_page(p, kind) for p in sorted(folder.glob("*.md")) if p.name.lower() != "readme.md")
    seen: dict[str, str] = {}
    for page in everything.pages:  # duplicate slugs are an error even between a draft and a live page
        if page.path in seen:
            raise ContentError(f"{page.source}: slug {page.slug!r} is already used by {seen[page.path]}")
        seen[page.path] = page.source
    result = ContentSet(
        guides=[g for g in everything.guides if include_drafts or not g.draft],
        posts=[p for p in everything.posts if include_drafts or not p.draft])
    result.guides.sort(key=lambda p: (p.title.lower()))
    result.posts.sort(key=lambda p: (p.published, p.slug), reverse=True)
    return result
