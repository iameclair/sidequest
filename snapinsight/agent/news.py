"""The news watcher: read RSS/Atom feeds, keep items that match the keywords in config.

Parsing uses the standard library only. `fetch_feeds` is the only function that touches the
network and it is only called in a real run; tests pass feed text straight to `parse_feed`.
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass

log = logging.getLogger("snapinsight")

ATOM = "{http://www.w3.org/2005/Atom}"


@dataclass
class NewsItem:
    title: str
    summary: str
    link: str
    published: str = ""
    source: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _clean(text: str | None) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"\s+([.,;:!?])", r"\1", text)


def parse_feed(text: str, source: str = "") -> list[NewsItem]:
    """Items from an RSS 2.0 or Atom document. A malformed document gives an empty list."""
    try:
        root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ET.ParseError as exc:
        log.warning("News feed %s is not valid XML: %s", source or "(unnamed)", exc)
        return []
    items: list[NewsItem] = []
    for node in root.iter("item"):  # RSS
        items.append(NewsItem(_clean(node.findtext("title")), _clean(node.findtext("description")),
                              (node.findtext("link") or "").strip(), (node.findtext("pubDate") or "").strip(), source))
    for node in root.iter(f"{ATOM}entry"):  # Atom
        link = ""
        for ln in node.findall(f"{ATOM}link"):
            if ln.get("rel", "alternate") == "alternate":
                link = (ln.get("href") or "").strip()
                break
        items.append(NewsItem(_clean(node.findtext(f"{ATOM}title")),
                              _clean(node.findtext(f"{ATOM}summary") or node.findtext(f"{ATOM}content")),
                              link, (node.findtext(f"{ATOM}updated") or "").strip(), source))
    return [i for i in items if i.title and i.link.startswith(("http://", "https://"))]


def matches_keywords(item: NewsItem, keywords: list[str]) -> list[str]:
    """Keywords found in the headline or summary: whole words, ignoring capitals."""
    haystack = f"{item.title} {item.summary}"
    return [k for k in keywords
            if re.search(r"(?<![\w-])" + r"\s+".join(re.escape(w) for w in k.split()) + r"(?![\w-])", haystack, re.I)]


def match_items(items: list[NewsItem], keywords: list[str], used_links: set[str]) -> list[NewsItem]:
    """Items that match a keyword and have not already been written up (by source link)."""
    used = {u.rstrip("/") for u in used_links}
    return [i for i in items if i.link.rstrip("/") not in used and matches_keywords(i, keywords)]


def fetch_feeds(urls: list[str], get=None) -> list[NewsItem]:
    """Download and parse every feed. A feed that fails is logged and skipped."""
    if get is None:
        import requests
        get = requests.get
    items: list[NewsItem] = []
    for url in urls:
        try:
            resp = get(url, timeout=30, headers={"User-Agent": "SnapInsight-news-watcher"})
            resp.raise_for_status()
            items += parse_feed(resp.text, url)
        except Exception as exc:  # network errors must not stop the agent
            log.warning("Could not read news feed %s: %s", url, exc)
    return items
