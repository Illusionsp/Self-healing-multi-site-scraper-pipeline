# self-healing-scraper

Production-grade, self-healing multi-site web scraper + market price intelligence pipeline (local-first, zero paid deps by default).

## Architecture (ASCII)

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         main.py (CLI)                                     │
│   --simulate-dom-break | --dashboard                                      │
└───────────────┬──────────────────────────────────────────────────────────┘
                │
                v
┌──────────────────────────────────────────────────────────────────────────┐
│                      core/runner.py (ScrapeRunner)                       │
│  - checkpointing (storage)  - run telemetry                              │
│  - orchestrates fetch → drift check → extract → heal → validate → store  │
└───────┬──────────────┬──────────────┬───────────────────┬────────────────┘
        │              │              │                   │
        v              v              v                   v
┌──────────────┐ ┌────────────┐ ┌──────────────┐ ┌────────────────────────┐
│ scrapers/*   │ │core/dom_   │ │ core/healer  │ │ storage/db.py (SQLite) │
│ BaseScraper  │ │monitor.py  │ │ Tier1 + Tier2│ │ runs, checkpoints,     │
│ versioned    │ │MD5 struct  │ │ heuristics + │ │ products, price_hist,  │
│ selectors    │ │fingerprint │ │ OpenRouter   │ │ heal_events, dom_events│
│ v2→v1        │ │+ drift log │ │ (free model) │ └──────────┬─────────────┘
└──────┬───────┘ └─────┬──────┘ └──────┬───────┘            │
       │               │               │                    v
       │               │               │          ┌────────────────────────┐
       │               │               │          │ dashboard/generate.py  │
       │               │               │          │ output/dashboard.html  │
       │               │               │          └────────────────────────┘
       v               v               v
   Playwright/HTTPX fetch   DOM_DRIFT_DETECTED   alerts (Telegram or console)
```

## Self-Healing Lifecycle

1. **Fetch** page (async HTTPX + jitter + retries via tenacity).
2. **DOM fingerprint** (MD5 of structural tags/classes/semantic IDs, ignoring scripts/styles). If baseline changes → log `DOM_DRIFT_DETECTED`.
3. **Extract** using versioned selectors (`SELECTORS` newest→oldest, e.g. `v2` then `v1`), validate with **Pydantic** (`ProductRecord`).
4. If drift detected or completeness `< 90%`:
   - **Tier 1 (heuristic):** look for `itemprop`, common `price/title/availability` patterns.
   - Re-extract/merge; if still invalid → **Tier 2 (LLM):** strip heavy tags, send compressed HTML to OpenRouter (`OPENROUTER_MODEL`, default `google/gemini-2.5-flash`) asking for strict JSON fields; on success validate + optionally store suggested selector into `data/healed_selectors.json`.
5. **Persist** product + `price_history`, write run telemetry, update checkpoints, generate dashboard.

## Quickstart

### Prereqs
- Python 3.11+
- (Optional) Playwright browsers not required for demo HTTP flow; install if you extend to browser fetching.

```bash
cd self-healing-scraper
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Seed demo data + generate dashboard

```bash
python seed_demo.py
python main.py --dashboard
```

Open `output/dashboard.html`.

### Run scraper (demo adapters)

```bash
python main.py
```

Seeded pages are checkpointed, so a plain run resumes and skips already-completed pages.

### Chaos test (simulate broken selectors)

```bash
python main.py --simulate-dom-break
```

This clears checkpoints for the affected sites, corrupts selector lookups, then exercises detection → Tier 1 heal → Pydantic validation → telemetry in one run. Use `--force` to re-scrape all pages without simulating a break:

```bash
python main.py --force
```

### Run tests

```bash
pytest tests/ -v
# works without pytest installed too:
python -m unittest discover -s tests -p 'test_*.py' -v
```

### Docker

```bash
docker compose up --build
```

By default the container runs `python main.py --dashboard` (edit `docker-compose.yml` command to run live scraping).

## Environment variables

Copy `.env.example` logic into your shell or `.env`:

- `OPENROUTER_API_KEY` (optional; Tier 2 LLM heal disabled if unset)
- `OPENROUTER_MODEL` (default: `google/gemini-2.5-flash`)
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (optional; alerts fall back to console)
- `DB_PATH`, `OUTPUT_DIR`, `DOM_FINGERPRINTS_PATH`, `HEALED_SELECTORS_PATH`

## Dependency strategy (zero paid deps, offline-friendly)

The pinned stack in `requirements.txt` is used **when installed**:
- Pydantic v2 for `ProductRecord` validation
- tenacity for exponential-backoff retries
- httpx + Playwright for async fetching
- python-dotenv, Jinja2, beautifulsoup4, lxml

Every optional dependency has an import-time fallback so the repo still runs in minimal environments:
- Pydantic → validated dataclass (`core.models`)
- tenacity → async retry loop (`scrapers/base.py`)
- httpx → `urllib` via `asyncio.to_thread`
- Playwright → skipped automatically if the package/browser is unavailable
- `USE_LOCAL_FIXTURES=true` (default) serves `fixtures/*.html` so demo/chaos runs are deterministic and network-free; set it to `false` for real sites (then `USE_PLAYWRIGHT` / httpx are used).

Schema backend can be checked with `core.models.SCHEMA_BACKEND`.

## Notes

- SQLite DB is stored under `data/scraper.db` by default.
- Demo fixtures live in `fixtures/`; `seed_demo.py` derives DOM baselines from those exact files.
- Checkpoints in `page_checkpoints` prevent duplicate rows; `--force` or `--simulate-dom-break` clears them for a fresh run.
