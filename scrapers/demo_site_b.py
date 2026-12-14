from __future__ import annotations

from scrapers.base import BaseScraper


class DemoSiteB(BaseScraper):
    site_id = "demo_site_b"
    site_name = "Demo Shop B"
    category = "books"
    fixture_file = "demo_site_b.html"
    start_urls = [
        "https://example.com/demo-b/product-1",
    ]
    SELECTORS = {
        "v2": {
            "title": "h2#title",
            "price": "data-price",
            "currency": "span.curr",
            "availability": "span.avail",
        },
        "v1": {
            "title": "h2",
            "price": ".price-tag",
            "currency": ".curr",
            "availability": ".avail",
        },
    }