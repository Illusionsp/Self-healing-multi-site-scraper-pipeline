from __future__ import annotations

from scrapers.base import BaseScraper


class DemoSiteA(BaseScraper):
    site_id = "demo_site_a"
    site_name = "Demo Shop A"
    category = "electronics"
    fixture_file = "demo_site_a.html"
    start_urls = [
        "https://example.com/demo-a/product-1",
    ]
    SELECTORS = {
        "v2": {
            "title": "h1.product-title",
            "price": "span.price",
            "currency": "span.currency",
            "availability": "div.availability",
        },
        "v1": {
            "title": "h1",
            "price": ".price",
            "currency": ".currency",
            "availability": ".stock",
        },
    }