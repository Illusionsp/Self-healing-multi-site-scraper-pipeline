from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from config.settings import Settings
from core.runner import ScrapeRunner
from scrapers.base import BaseScraper
from storage.db import Database


class CheckpointScraper(BaseScraper):
    site_id = "checkpoint_site"
    category = "test"
    start_urls = ["https://example.com/checkpoint"]
    SELECTORS = {
        "v1": {
            "title": "h1",
            "price": ".price",
            "currency": ".currency",
            "availability": ".availability",
        }
    }


HTML = "<html><body><h1>Item</h1><span class='price'>5.00</span><span class='currency'>USD</span><span class='availability'>In Stock</span></body></html>"


class TestCheckpoints(unittest.TestCase):
    def test_force_re_scrapes_completed_page(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            settings = Settings(
                db_path=td_path / "t.db",
                output_dir=td_path / "out",
                dom_fingerprints_path=td_path / "fp.json",
                healed_selectors_path=td_path / "healed.json",
                use_local_fixtures=False,
            )
            settings.ensure_dirs()
            db = Database(settings)
            scraper = CheckpointScraper(settings)

            async def fake_fetch(url: str) -> str:
                return HTML

            scraper._fetch_html = fake_fetch  # type: ignore
            runner = ScrapeRunner(settings, db)

            first = asyncio.run(runner.run_scraper(scraper))
            self.assertEqual(first["pages_scraped"], 1)
            self.assertTrue(db.is_done(scraper.site_id, scraper.start_urls[0]))

            skipped = asyncio.run(runner.run_scraper(scraper))
            self.assertEqual(skipped["pages_scraped"], 0)

            forced = asyncio.run(runner.run_scraper(scraper, force=True))
            self.assertEqual(forced["pages_scraped"], 1)


if __name__ == "__main__":
    unittest.main()
