from __future__ import annotations

import time
from typing import Any, Dict, Optional

from config.settings import Settings
from core.alerts import send_alert
from core.dom_monitor import DOMMonitor
from core.healer import Healer
from scrapers.base import BaseScraper, ExtractionResult
from storage.db import Database


class ScrapeRunner:
    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self.dom_monitor = DOMMonitor(settings.dom_fingerprints_path)
        self.healer = Healer(settings)

    async def run_scraper(
        self,
        scraper: BaseScraper,
        simulate_dom_break: bool = False,
        force: bool = False,
    ) -> Dict[str, Any]:
        scraper.simulate_dom_break = simulate_dom_break
        if force or simulate_dom_break:
            self.db.reset_checkpoints(scraper.site_id)
        run_id = self.db.start_run(scraper.site_id)
        start = time.perf_counter()
        pages_scraped = 0
        heal_count = 0
        selector_version_used: Optional[str] = None
        status = "success"
        notes = ""

        for url in scraper.start_urls:
            try:
                if self.db.is_done(scraper.site_id, url):
                    continue
                html = await scraper._fetch_html(url)
                drifted, new_fp, old_fp = self.dom_monitor.check(f"{scraper.site_id}:{url}", html)
                # extract via selectors
                result: ExtractionResult = await scraper.extract(url, html, heuristic_fields=None)
                completeness = result.completeness

                if drifted or completeness < self.settings.min_completeness:
                    reason = "DOM_DRIFT_DETECTED" + ("" if drifted else f"(LOW_COMPLETENESS_{completeness:.2f})")
                    self.db.log_dom_event(scraper.site_id, url, drifted, old_fp, new_fp, completeness)
                    await send_alert(self.settings, f"[DOM_DRIFT] site={scraper.site_id} url={url} reason={reason}")

                    # Tier 1
                    t1 = self.healer.tier1_heuristic(html)
                    heuristic_fields = t1.fields if t1.success else None
                    if t1.success:
                        heal_count += 1
                        self.db.log_heal_event(scraper.site_id, url, 1, reason, result.selector_version_used, True, t1.notes)
                        await send_alert(self.settings, f"[HEALED Tier1] site={scraper.site_id} url={url}")
                    # Re-extract with heuristics
                    result = await scraper.extract(url, html, heuristic_fields=heuristic_fields)
                    completeness = result.completeness

                    # Tier 2 if still not valid
                    if result.record is None or completeness < self.settings.min_completeness:
                        t2 = await self.healer.tier2_llm(html, scraper.site_id)
                        if t2.success:
                            merged = dict(result.raw_fields)
                            merged.update(t2.fields)
                            # try validate again
                            rec = scraper._validate_record(merged, url)
                            if rec:
                                result.record = rec
                                result.completeness = 1.0
                                heal_count += 1
                                self.db.log_heal_event(scraper.site_id, url, 2, reason, result.selector_version_used, True, t2.notes)
                                await send_alert(self.settings, f"[HEALED Tier2] site={scraper.site_id} url={url}")
                            else:
                                self.db.log_heal_event(scraper.site_id, url, 2, reason, result.selector_version_used, False, "validation failed after llm")
                        else:
                            self.db.log_heal_event(scraper.site_id, url, 2, reason, result.selector_version_used, False, t2.notes)

                if result.record is not None:
                    self.db.upsert_product_and_price(scraper.site_id, result.record)
                    self.db.checkpoint_done(scraper.site_id, url, run_id)
                    pages_scraped += 1
                    if result.selector_version_used:
                        selector_version_used = result.selector_version_used
                else:
                    notes = (notes + f" | failed:{url}")[:500]
                    status = "partial"
            except Exception as e:
                status = "partial"
                notes = (notes + f" | err:{type(e).__name__}")[:500]

        self.dom_monitor.save()
        latency_ms = (time.perf_counter() - start) * 1000.0
        uptime_pct = 100.0 if status == "success" else (80.0 if pages_scraped > 0 else 0.0)
        self.db.finish_run(run_id, status, pages_scraped, selector_version_used, heal_count, latency_ms, uptime_pct, notes)
        return {
            "run_id": run_id,
            "site_id": scraper.site_id,
            "status": status,
            "pages_scraped": pages_scraped,
            "heal_count": heal_count,
            "latency_ms": latency_ms,
        }