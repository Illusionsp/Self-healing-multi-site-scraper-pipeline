from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional offline fallback

    def load_dotenv() -> None:
        return None


load_dotenv()

_ROOT = Path(__file__).resolve().parents[1]


def _path(name: str, default: Path) -> Path:
    return Path(os.getenv(name, str(default)))


@dataclass
class Settings:
    base_dir: Path = field(default_factory=lambda: _ROOT)
    db_path: Path = field(default_factory=lambda: _path("DB_PATH", _ROOT / "data" / "scraper.db"))
    output_dir: Path = field(default_factory=lambda: _path("OUTPUT_DIR", _ROOT / "output"))
    dashboard_path: Path = field(default_factory=lambda: _path("DASHBOARD_PATH", _ROOT / "output" / "dashboard.html"))
    fixtures_dir: Path = field(default_factory=lambda: _path("FIXTURES_DIR", _ROOT / "fixtures"))
    dom_fingerprints_path: Path = field(default_factory=lambda: _path("DOM_FINGERPRINTS_PATH", _ROOT / "data" / "dom_fingerprints.json"))
    healed_selectors_path: Path = field(default_factory=lambda: _path("HEALED_SELECTORS_PATH", _ROOT / "data" / "healed_selectors.json"))
    openrouter_api_key: str = field(default_factory=lambda: os.getenv("OPENROUTER_API_KEY", ""))
    openrouter_model: str = field(default_factory=lambda: os.getenv("OPENROUTER_MODEL", "google/gemini-2.5-flash"))
    openrouter_base_url: str = field(default_factory=lambda: os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"))
    telegram_bot_token: str = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN", ""))
    telegram_chat_id: str = field(default_factory=lambda: os.getenv("TELEGRAM_CHAT_ID", ""))
    min_completeness: float = field(default_factory=lambda: float(os.getenv("MIN_COMPLETENESS", "0.90")))
    request_jitter_min: float = field(default_factory=lambda: float(os.getenv("REQUEST_JITTER_MIN", "1.0")))
    request_jitter_max: float = field(default_factory=lambda: float(os.getenv("REQUEST_JITTER_MAX", "3.0")))
    playwright_headless: bool = field(default_factory=lambda: os.getenv("PLAYWRIGHT_HEADLESS", "true").lower() == "true")
    playwright_timeout_ms: int = field(default_factory=lambda: int(os.getenv("PLAYWRIGHT_TIMEOUT_MS", "15000")))
    use_playwright: bool = field(default_factory=lambda: os.getenv("USE_PLAYWRIGHT", "true").lower() == "true")
    use_local_fixtures: bool = field(default_factory=lambda: os.getenv("USE_LOCAL_FIXTURES", "true").lower() == "true")

    def ensure_dirs(self) -> None:
        for directory in (self.db_path.parent, self.output_dir, self.dom_fingerprints_path.parent, self.healed_selectors_path.parent):
            directory.mkdir(parents=True, exist_ok=True)


def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
