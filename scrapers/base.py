from __future__ import annotations

import asyncio
import importlib.util
import random
import urllib.request
from abc import ABC
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.html_utils import make_soup
from core.models import ProductRecord, ValidationError, utcnow
from config.settings import Settings

try:  # optional async HTTP client
    import httpx

    _HAS_HTTPX = True
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore
    _HAS_HTTPX = False

try:  # optional retry policy
    from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

    _HAS_TENACITY = True
except ImportError:  # pragma: no cover
    _HAS_TENACITY = False

_HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None


USER_AGENTS = [
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36",
]


def _retry_async(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Tenacity when available, transparent passthrough otherwise."""
    if not _HAS_TENACITY:
        return fn
    return retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=6),
        retry=retry_if_exception_type(Exception),
    )(fn)


class PlaywrightFetcher:
    """Async Playwright fetcher; used when Playwright and browsers are installed."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def fetch(self, url: str, headers: Dict[str, str]) -> Optional[str]:
        if not _HAS_PLAYWRIGHT or not self.settings.use_playwright:
            return None
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=self.settings.playwright_headless)
            try:
                page = await browser.new_page(
                    user_agent=headers.get("User-Agent"),
                    locale="en-US",
                )
                await page.goto(url, wait_until="domcontentloaded", timeout=self.settings.playwright_timeout_ms)
                return await page.content()
            finally:
                await browser.close()


@dataclass
class ExtractionResult:
    record: Optional[ProductRecord]
    selector_version_used: Optional[str]
    completeness: float
    raw_fields: Dict[str, Any]
    html: str


class BaseScraper(ABC):
    site_id: str = "base"
    site_name: str = "Base Site"
    start_urls: List[str] = []
    category: str = "general"
    fixture_file: str = ""
    SELECTORS: Dict[str, Dict[str, str]] = {"v1": {}}

    def __init__(self, settings: Settings, simulate_dom_break: bool = False) -> None:
        self.settings = settings
        self.simulate_dom_break = simulate_dom_break
        self._playwright = PlaywrightFetcher(settings)

    def _selectors_ordered(self) -> List[Tuple[str, Dict[str, str]]]:
        items = list(self.SELECTORS.items())

        def keyfn(kv: Tuple[str, Dict[str, str]]) -> int:
            try:
                return int(kv[0].lower().replace("v", ""))
            except ValueError:
                return 0

        items.sort(key=keyfn, reverse=True)
        return items

    def _maybe_break_selectors(self, selectors: Dict[str, str]) -> Dict[str, str]:
        if not self.simulate_dom_break:
            return selectors
        return {k: (v + "__does_not_exist__" if v else v) for k, v in selectors.items()}

    async def _fetch_html(self, url: str) -> str:
        await asyncio.sleep(random.uniform(self.settings.request_jitter_min, self.settings.request_jitter_max))
        headers = {"User-Agent": random.choice(USER_AGENTS), "Accept-Language": "en-US,en;q=0.9"}
        return await self._fetch_with_retries(url, headers)

    def _urllib_get(self, url: str, headers: Dict[str, str]) -> str:
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read().decode("utf-8", errors="ignore")

    async def _fetch_once(self, url: str, headers: Dict[str, str]) -> str:
        # Offline demo fixtures keep the chaos test deterministic and network-free.
        if self.settings.use_local_fixtures and self.fixture_file:
            path = self.settings.fixtures_dir / self.fixture_file
            if path.exists():
                return path.read_text(encoding="utf-8")

        try:
            html = await self._playwright.fetch(url, headers)
            if html:
                return html
        except Exception:
            pass  # fall through to HTTP client

        if _HAS_HTTPX:
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
                resp = await client.get(url, headers=headers)
                resp.raise_for_status()
                return resp.text
        return await asyncio.to_thread(self._urllib_get, url, headers)

    @_retry_async
    async def _fetch_with_retries(self, url: str, headers: Dict[str, str]) -> str:
        if _HAS_TENACITY:
            return await self._fetch_once(url, headers)
        last_err: Optional[Exception] = None
        for attempt in range(3):
            try:
                return await self._fetch_once(url, headers)
            except Exception as e:
                last_err = e
                await asyncio.sleep(0.5 * (2 ** attempt))
        if last_err:
            raise last_err
        return ""

    def _extract_with_selectors(self, html: str, url: str, selectors: Dict[str, str]) -> Dict[str, Any]:
        soup = make_soup(html)
        out: Dict[str, Any] = {}
        specs = {
            "title": selectors.get("title"),
            "price_raw": selectors.get("price"),
            "currency": selectors.get("currency"),
            "availability": selectors.get("availability"),
        }
        for key, selector in specs.items():
            if not selector:
                continue
            el = soup.select_one(selector)
            out[key] = el.get_text(strip=True) if el else None
        return out

    def _parse_price(self, price_raw: Optional[str]) -> Optional[float]:
        if price_raw is None:
            return None
        s = "".join(ch for ch in price_raw if ch.isdigit() or ch in ".-,")
        s = s.replace(",", "")
        try:
            return float(s)
        except ValueError:
            return None

    def _compute_completeness(self, fields: Dict[str, Any]) -> float:
        needed = ("title", "price", "currency", "availability")
        ok = sum(1 for k in needed if fields.get(k) not in (None, "") and str(fields.get(k)).strip() != "")
        return ok / len(needed)

    def _validate_record(self, fields: Dict[str, Any], url: str) -> Optional[ProductRecord]:
        try:
            return ProductRecord(
                title=fields.get("title"),
                price=fields.get("price"),
                currency=fields.get("currency"),
                availability=fields.get("availability"),
                url=url,
                category=fields.get("category", self.category),
                scraped_at=utcnow(),
            )
        except ValidationError:
            return None

    async def extract(self, url: str, html: str, heuristic_fields: Optional[Dict[str, Any]] = None) -> ExtractionResult:
        for ver, sels in self._selectors_ordered():
            raw = self._extract_with_selectors(html, url, self._maybe_break_selectors(sels))
            fields: Dict[str, Any] = {
                "title": raw.get("title"),
                "price": self._parse_price(raw.get("price_raw")),
                "currency": raw.get("currency") or "USD",
                "availability": raw.get("availability") or "Unknown",
                "category": self.category,
            }
            if heuristic_fields:
                for k, v in heuristic_fields.items():
                    if fields.get(k) in (None, "", "Unknown") and v not in (None, ""):
                        fields[k] = v
            completeness = self._compute_completeness(fields)
            rec = self._validate_record(fields, url)
            if rec is not None and completeness >= 1.0:
                return ExtractionResult(rec, ver, completeness, fields, html)

        fields2: Dict[str, Any] = {"currency": "USD", "availability": "Unknown", "category": self.category}
        if heuristic_fields:
            fields2.update({k: v for k, v in heuristic_fields.items() if v not in (None, "")})
        completeness2 = self._compute_completeness(fields2)
        return ExtractionResult(self._validate_record(fields2, url), None, completeness2, fields2, html)
