from __future__ import annotations

import asyncio
import unittest
from pathlib import Path

from config.settings import Settings
from core.runner import ScrapeRunner
from scrapers.base import BaseScraper
from storage.db import Database


HTML_OK = """
<html><body>
  <div><h1 class="product-title">Test Item</h1>
    <span class="currency">USD</span><span class="price">12.34</span>
    <div class="availability">In Stock</div>
  </div>
</body></html>
"""

HTML_BROKEN_STRUCTURE = """
<html><body>
  <main id="content-root"><h2 id="item-name">Test Item</h2>
    <div data-price="12.34" class="cost-box">12.34</div>
    <span class="money">USD</span>
    <p class="stock-state">Available</p>
  </main>
</body></html>
"""


class DummyScraper(BaseScraper):
    site_id = "dummy_site"
    site_name = "Dummy"
    category = "test"
    start_urls = ["https://example.com/item"]
    SELECTORS = {
        "v2": {
            "title": "h1.product-title",
            "price": "span.price",
            "currency": "span.currency",
            "availability": "div.availability",
        }
    }

    async def _fetch_html(self, url: str) -> str:  # type: ignore[override]
        # first call returns OK baseline context not directly used; return broken to force drift+heal
        return HTML_BROKEN_STRUCTURE


class TestHealingFlow(unittest.TestCase):
    def test_simulated_break_and_heal_mocked(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            settings = Settings(
                db_path=td_path / "t.db",
                output_dir=td_path / "out",
                dom_fingerprints_path=td_path / "fp.json",
                healed_selectors_path=td_path / "healed.json",
                openrouter_api_key="",
            )
            settings.ensure_dirs()
            db = Database(settings)
            runner = ScrapeRunner(settings, db)
            scraper = DummyScraper(settings, simulate_dom_break=True)

            async def fake_fetch(url: str) -> str:
                return HTML_BROKEN_STRUCTURE

            scraper._fetch_html = fake_fetch  # type: ignore

            async def fake_tier2(html: str, site_id: str):
                from core.healer import HealResult
                return HealResult(
                    fields={"title": "Test Item", "price": 12.34, "currency": "USD", "availability": "Available"},
                    tier=2,
                    success=True,
                    notes="mocked llm",
                )

            runner.healer.tier2_llm = fake_tier2  # type: ignore
            res = asyncio.run(runner.run_scraper(scraper, simulate_dom_break=True))
            self.assertGreaterEqual(res["pages_scraped"], 1)
            self.assertGreaterEqual(res["heal_count"], 1)


if __name__ == "__main__":
    unittest.main()