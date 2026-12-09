"""Settings for the agent, read from config/agent.yml (with the same defaults as the file)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


@dataclass
class AgentConfig:
    drop_min_gbp: float = 1.0
    drop_min_percent: float = 10.0
    max_posts_per_day: int = 1
    max_posts_per_week: int = 4
    roundup_weekday: int = 0  # Monday
    price_alert_days: int = 14
    repeat_window_days: int = 14
    auto_publish: dict = field(default_factory=dict)
    model: str = "claude-sonnet-5-5"
    max_model_calls_per_day: int = 2
    news_feeds: list[str] = field(default_factory=list)
    news_keywords: list[str] = field(default_factory=list)
    callout_days: int = 90  # how long a news callout stays on deal pages

    @classmethod
    def load(cls, path: Path | None = None) -> "AgentConfig":
        raw = yaml.safe_load(Path(path or ROOT / "config" / "agent.yml").read_text()) or {}
        th, caps = raw.get("thresholds") or {}, raw.get("caps") or {}
        day = str(raw.get("roundup_weekday", "monday")).strip().lower()
        if day not in WEEKDAYS:
            raise ValueError(f"config/agent.yml: roundup_weekday must be one of {', '.join(WEEKDAYS)}, got {day!r}")
        base = cls()
        return cls(
            drop_min_gbp=float(th.get("drop_min_gbp", base.drop_min_gbp)),
            drop_min_percent=float(th.get("drop_min_percent", base.drop_min_percent)),
            max_posts_per_day=int(caps.get("max_posts_per_day", base.max_posts_per_day)),
            max_posts_per_week=int(caps.get("max_posts_per_week", base.max_posts_per_week)),
            roundup_weekday=WEEKDAYS.index(day),
            price_alert_days=int(raw.get("price_alert_days", base.price_alert_days)),
            repeat_window_days=int(raw.get("repeat_window_days", base.repeat_window_days)),
            auto_publish={str(k): bool(v) for k, v in (raw.get("auto_publish") or {}).items()},
            model=str(raw.get("model") or base.model),
            max_model_calls_per_day=int(raw.get("max_model_calls_per_day", base.max_model_calls_per_day)),
            news_feeds=[str(u) for u in raw.get("news_feeds") or []],
            news_keywords=[str(k) for k in raw.get("news_keywords") or []],
            callout_days=int(raw.get("callout_days", base.callout_days)),
        )
