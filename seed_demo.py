from __future__ import annotations

import json

from config.settings import get_settings
from core.dom_monitor import compute_structural_fingerprint
from core.models import ProductRecord, utcnow
from storage.db import Database


def seed() -> None:
    settings = get_settings()
    settings.ensure_dirs()
    db = Database(settings)

    fingerprints = {
        "demo_site_a:https://example.com/demo-a/product-1": compute_structural_fingerprint(
            (settings.fixtures_dir / "demo_site_a.html").read_text(encoding="utf-8")
        ).fingerprint,
        "demo_site_b:https://example.com/demo-b/product-1": compute_structural_fingerprint(
            (settings.fixtures_dir / "demo_site_b.html").read_text(encoding="utf-8")
        ).fingerprint,
    }
    settings.dom_fingerprints_path.write_text(json.dumps(fingerprints, indent=2), encoding="utf-8")

    run_id = db.start_run("demo_site_a")
    rec_a = ProductRecord(
        title="Demo Phone A",
        price=499.99,
        currency="USD",
        availability="In Stock",
        url="https://example.com/demo-a/product-1",
        category="electronics",
        scraped_at=utcnow(),
    )
    db.upsert_product_and_price("demo_site_a", rec_a)
    db.checkpoint_done("demo_site_a", rec_a.url, run_id)
    db.finish_run(run_id, "success", 1, "v2", 0, 120.0, 100.0, "seeded")

    run_id2 = db.start_run("demo_site_b")
    rec_b = ProductRecord(
        title="Demo Book B",
        price=29.90,
        currency="EUR",
        availability="Limited",
        url="https://example.com/demo-b/product-1",
        category="books",
        scraped_at=utcnow(),
    )
    db.upsert_product_and_price("demo_site_b", rec_b)
    db.checkpoint_done("demo_site_b", rec_b.url, run_id2)
    db.finish_run(run_id2, "success", 1, "v1", 0, 95.0, 100.0, "seeded")

    print("Seed complete:", settings.db_path)


if __name__ == "__main__":
    seed()
