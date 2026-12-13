"""Offline parser tests for the real central-bank RSS news provider."""

from app.news_engine.providers.central_bank_rss import parse_feed

SAMPLE = """<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Federal Reserve issues FOMC statement on US economy</title>
<link>https://www.federalreserve.gov/example.htm</link>
<description>...</description><pubDate>Mon, 14 Dec 2026 19:00:00 GMT</pubDate></item>
<item><title>ECB publishes euro area monetary policy decisions</title>
<link>https://www.ecb.europa.eu/example</link>
<description>Euro area inflation...</description><pubDate>Mon, 14 Dec 2026 13:45:00 +0000</pubDate></item>
</channel></rss>"""


def test_parse_feed_real_items_with_relevance():
    items = parse_feed(SAMPLE, "Federal Reserve")
    assert len(items) == 2
    assert items[0].headline.startswith("Federal Reserve")
    assert "EUR/USD" in items[0].relevant_instruments  # USD keywords -> USD pairs
    assert items[1].relevant_instruments == ("EUR/USD",)
    assert items[0].provider == "central_bank_rss"
    assert items[0].url.startswith("https://")


def test_parse_feed_bad_xml_returns_empty():
    assert parse_feed("not xml", "X") == []
