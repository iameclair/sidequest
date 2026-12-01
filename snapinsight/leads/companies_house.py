"""Minimal Companies House API client for newly incorporated companies.

Free API key: https://developer.company-information.service.gov.uk/
Rate limit is 600 requests per 5 minutes; a week of incorporations needs only a handful.
"""

from __future__ import annotations

import logging
import time
from datetime import date, timedelta
from typing import Iterator

import requests

BASE_URL = "https://api.company-information.service.gov.uk"
PAGE_SIZE = 1000  # smaller pages are far more reliable than the 5000 maximum

log = logging.getLogger(__name__)


class CompaniesHouseError(RuntimeError):
    pass


class CompaniesHouseClient:
    def __init__(self, api_key: str, session: requests.Session | None = None,
                 max_retries: int = 5, sleep=time.sleep):
        if not api_key:
            raise CompaniesHouseError("COMPANIES_HOUSE_API_KEY is not set")
        self._session = session or requests.Session()
        # The API uses HTTP basic auth: the key is the username, the password is blank.
        self._session.auth = (api_key, "")
        self._max_retries = max_retries
        self._sleep = sleep

    def _get(self, path: str, params: dict) -> dict:
        for attempt in range(self._max_retries):
            resp = self._session.get(f"{BASE_URL}{path}", params=params, timeout=60)
            if resp.status_code == 429 or resp.status_code >= 500:
                # Back off on rate limiting or a server hiccup, then retry.
                log.warning("Companies House returned %s (attempt %d): %s",
                            resp.status_code, attempt + 1, resp.text[:200])
                self._sleep(min(60, 5 * 2 ** attempt))
                continue
            if resp.status_code == 404:
                return {"items": [], "hits": 0}  # no results for that range
            if resp.status_code != 200:
                raise CompaniesHouseError(f"{resp.status_code} from Companies House: {resp.text[:300]}")
            return resp.json()
        raise CompaniesHouseError(f"Gave up after {self._max_retries} retries on {path}")

    def incorporated_between(self, start: date, end: date) -> Iterator[dict]:
        """Yield every active company incorporated from `start` to `end` inclusive.

        Asks one day at a time: a single day is a few thousand companies, which keeps
        each search small and well inside the endpoint's result limits.
        """
        day = start
        while day <= end:
            yield from self._incorporated_on(day)
            day += timedelta(days=1)

    def _incorporated_on(self, day: date) -> Iterator[dict]:
        start_index = 0
        while True:
            data = self._get("/advanced-search/companies", {
                "incorporated_from": day.isoformat(),
                "incorporated_to": day.isoformat(),
                "company_status": "active",
                "size": PAGE_SIZE,
                "start_index": start_index,
            })
            items = data.get("items") or []
            yield from items
            start_index += len(items)
            if not items or len(items) < PAGE_SIZE:
                break
