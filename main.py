from __future__ import annotations

import argparse
import asyncio

from config.settings import get_settings
from core.runner import ScrapeRunner
from dashboard.generate import generate_dashboard
from scrapers.demo_site_a import DemoSiteA
from scrapers.demo_site_b import DemoSiteB
from storage.db import Database


def get_scrapers(settings, simulate_dom_break: bool):
    return [
        DemoSiteA(settings, simulate_dom_break=simulate_dom_break),
        DemoSiteB(settings, simulate_dom_break=simulate_dom_break),
    ]


async def run_all(simulate_dom_break: bool, dashboard_only: bool, force: bool = False) -> None:
    settings = get_settings()
    db = Database(settings)
    if dashboard_only:
        path = generate_dashboard(settings, db)
        print(f"Dashboard generated: {path}")
        return

    runner = ScrapeRunner(settings, db)
    for scraper in get_scrapers(settings, simulate_dom_break):
        result = await runner.run_scraper(scraper, simulate_dom_break=simulate_dom_break, force=force)
        print(f"[RUN] {result}")

    path = generate_dashboard(settings, db)
    print(f"Dashboard generated: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Self-Healing Multi-Site Scraper")
    parser.add_argument("--simulate-dom-break", action="store_true", help="Corrupt selectors to simulate DOM break and trigger healing")
    parser.add_argument("--force", action="store_true", help="Ignore page checkpoints and re-scrape every page")
    parser.add_argument("--dashboard", action="store_true", help="Only generate dashboard from existing DB")
    args = parser.parse_args()
    asyncio.run(
        run_all(
            simulate_dom_break=args.simulate_dom_break,
            dashboard_only=args.dashboard,
            force=args.force,
        )
    )


if __name__ == "__main__":
    main()
