from __future__ import annotations

import asyncio
import json
import logging
import urllib.request

from config.settings import Settings

try:
    import httpx

    _HAS_HTTPX = True
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore
    _HAS_HTTPX = False

logger = logging.getLogger(__name__)


async def send_alert(settings: Settings, message: str) -> None:
    token = settings.telegram_bot_token.strip()
    chat_id = settings.telegram_chat_id.strip()
    if not token or not chat_id:
        logger.info("ALERT (console fallback): %s", message)
        print(f"[ALERT] {message}")
        return
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": message}
    try:
        if _HAS_HTTPX:
            async with httpx.AsyncClient(timeout=15.0) as client:
                await client.post(url, json=payload)
            return

        def _post() -> None:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                resp.read()

        await asyncio.to_thread(_post)
    except Exception as e:
        logger.warning("Telegram alert failed: %s", e)
        print(f"[ALERT][fallback] {message}")
