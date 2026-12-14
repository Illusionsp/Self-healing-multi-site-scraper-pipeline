from __future__ import annotations

import asyncio
import json
import re
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, Optional

from core.html_utils import make_soup, strip_heavy_tags
from config.settings import Settings

try:
    import httpx

    _HAS_HTTPX = True
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore
    _HAS_HTTPX = False


JSON_SCHEMA = """{
  "type": "object",
  "required": ["title", "price", "currency", "availability"],
  "properties": {
    "title": {"type": "string"},
    "price": {"type": "number"},
    "currency": {"type": "string"},
    "availability": {"type": "string"},
    "suggested_selector": {"type": ["string", "null"]}
  },
  "additionalProperties": false
}"""


@dataclass
class HealResult:
    fields: Dict[str, Any]
    tier: int
    success: bool
    notes: str = ""
    suggested_selector: Optional[str] = None


class Healer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.healed_path = settings.healed_selectors_path

    def tier1_heuristic(self, html: str) -> HealResult:
        soup = make_soup(html)
        fields: Dict[str, Any] = {}
        el = soup.select_one("h1") or soup.select_one("h2") or soup.select_one("[itemprop='name']")
        if el:
            fields["title"] = el.get_text(strip=True)
        og = soup.select_one("meta[property='og:title']")
        if og and og.get("content"):
            fields.setdefault("title", og.get("content", "").strip())
        pel = (
            soup.select_one("[itemprop='price']")
            or soup.select_one("[class*='price']")
            or soup.select_one("[id*='price']")
            or soup.select_one("meta[property='product:price:amount']")
        )
        if pel:
            fields["price_raw"] = pel.get("content") if pel.name == "meta" else pel.get_text(strip=True)
        cel = soup.select_one("[itemprop='priceCurrency']") or soup.select_one("meta[property='product:price:currency']")
        if cel:
            fields["currency"] = cel.get("content") if cel.name == "meta" else cel.get_text(strip=True)
        ael = soup.select_one("[itemprop='availability']") or soup.select_one("[class*='avail']")
        if ael:
            fields["availability"] = ael.get("content") if ael.name == "meta" else ael.get_text(strip=True)
        if "price_raw" in fields:
            raw = str(fields.pop("price_raw"))
            digits = "".join(ch for ch in raw if ch.isdigit() or ch in ".-,").replace(",", "")
            try:
                fields["price"] = float(digits)
            except ValueError:
                pass
        success = all(k in fields and fields[k] not in (None, "") for k in ("title", "price"))
        return HealResult(fields=fields, tier=1, success=success, notes="heuristic patterns")

    def _strip_html(self, html: str, limit: int = 12000) -> str:
        soup = strip_heavy_tags(make_soup(html))
        text = str(soup)
        return text[:limit]

    async def _post_json(self, url: str, headers: Dict[str, str], payload: Dict[str, Any]) -> Dict[str, Any]:
        if _HAS_HTTPX:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                return resp.json()

        def _sync() -> Dict[str, Any]:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8", errors="ignore"))

        return await asyncio.to_thread(_sync)

    async def tier2_llm(self, html: str, site_id: str) -> HealResult:
        if not self.settings.openrouter_api_key:
            return HealResult(fields={}, tier=2, success=False, notes="OPENROUTER_API_KEY not set; skipping LLM heal")
        prompt = (
            "Extract product fields from the HTML snippet. Reply with ONLY JSON matching this schema:\n"
            + JSON_SCHEMA
            + "\n\nHTML:\n"
            + self._strip_html(html)
        )
        headers = {
            "Authorization": f"Bearer {self.settings.openrouter_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.openrouter_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
        }
        try:
            data = await self._post_json(f"{self.settings.openrouter_base_url}/chat/completions", headers, payload)
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            m = re.search(r"\{[\s\S]*\}", content)
            if not m:
                return HealResult(fields={}, tier=2, success=False, notes="LLM returned non-JSON")
            obj = json.loads(m.group(0))
            fields: Dict[str, Any] = {}
            if obj.get("title"):
                fields["title"] = str(obj["title"]).strip()
            if obj.get("price") is not None:
                try:
                    fields["price"] = float(obj["price"])
                except (TypeError, ValueError):
                    pass
            if obj.get("currency"):
                fields["currency"] = str(obj["currency"]).strip().upper()
            if obj.get("availability"):
                fields["availability"] = str(obj["availability"]).strip()
            suggested = obj.get("suggested_selector")
            success = all(k in fields and fields[k] not in (None, "") for k in ("title", "price", "currency", "availability"))
            if suggested:
                self._save_healed_selector(site_id, str(suggested))
            return HealResult(fields=fields, tier=2, success=success, notes="llm healed", suggested_selector=suggested)
        except Exception as e:
            return HealResult(fields={}, tier=2, success=False, notes=f"llm error: {type(e).__name__}")

    def _save_healed_selector(self, site_id: str, selector: str) -> None:
        data: Dict[str, Any] = {}
        if self.healed_path.exists():
            try:
                data = json.loads(self.healed_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                data = {}
        data.setdefault(site_id, []).append({"selector": selector})
        self.healed_path.parent.mkdir(parents=True, exist_ok=True)
        self.healed_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
