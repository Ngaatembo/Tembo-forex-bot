"""
Real free news provider: official central-bank RSS feeds (no API key).

Sources (verified live 2026-12-13, HTTP 200 RSS 2.0):
- Federal Reserve press releases   https://www.federalreserve.gov/feeds/press_all.xml
- European Central Bank press       https://www.ecb.europa.eu/rss/press.html
- Bank of England news              https://www.bankofengland.co.uk/rss/news

These are the primary sources that actually move EUR/USD, GBP/USD and
gold. No headlines are invented: every item is a real feed entry with its
real publication time and link. Relevance tagging reuses the transparent
keyword table in relevance.py.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Optional
from xml.etree import ElementTree as ET

import httpx

from app.news_engine.interfaces import NewsProvider
from app.news_engine.models import NewsItem
from app.news_engine.relevance import instruments_relevant_to_text

FEEDS = (
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("European Central Bank", "https://www.ecb.europa.eu/rss/press.html"),
    ("Bank of England", "https://www.bankofengland.co.uk/rss/news"),
)


def parse_feed(xml_text: str, source_name: str, provider: str = "central_bank_rss") -> list[NewsItem]:
    """Parse one RSS 2.0 document. Pure function — unit-tested offline."""
    items: list[NewsItem] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return items
    for node in root.iter("item"):
        title = (node.findtext("title") or "").strip()
        link = (node.findtext("link") or "").strip()
        if not title:
            continue
        summary = (node.findtext("description") or "").strip() or None
        raw_date = node.findtext("pubDate") or node.findtext("date") or ""
        try:
            ts = parsedate_to_datetime(raw_date)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        items.append(NewsItem(
            news_id=hashlib.sha1(f"{link}|{title}".encode()).hexdigest()[:16],
            timestamp=ts.astimezone(timezone.utc),
            headline=title,
            summary=summary[:500] if summary else None,
            source=source_name,
            url=link or None,
            category="central_bank",
            relevant_instruments=instruments_relevant_to_text(title, summary),
            sentiment=None,
            provider=provider,
        ))
    return items


class CentralBankRssNewsProvider(NewsProvider):
    def __init__(self):
        self._client = httpx.AsyncClient(timeout=20.0, headers={"User-Agent": "Tembo/1.0 (self-hosted research)"})

    async def get_recent_news(self, category: str = "forex", limit: int = 50) -> list[NewsItem]:
        collected: list[NewsItem] = []
        errors: list[str] = []
        for source_name, url in FEEDS:
            try:
                resp = await self._client.get(url)
                resp.raise_for_status()
                collected.extend(parse_feed(resp.text, source_name))
            except Exception as exc:  # one dead feed must not kill the others
                errors.append(f"{source_name}: {type(exc).__name__}")
        if not collected:
            raise RuntimeError(f"All central-bank RSS feeds unavailable ({'; '.join(errors)})")
        collected.sort(key=lambda i: i.timestamp, reverse=True)
        seen: set[str] = set()
        unique: list[NewsItem] = []
        for item in collected:
            if item.news_id not in seen:
                seen.add(item.news_id)
                unique.append(item)
        return unique[:limit]
