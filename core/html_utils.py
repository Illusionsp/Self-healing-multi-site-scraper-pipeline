from __future__ import annotations

import importlib.util
from typing import Any

from bs4 import BeautifulSoup

PARSER = "lxml" if importlib.util.find_spec("lxml") else "html.parser"
HEAVY_TAGS = ("script", "style", "svg", "noscript")


def make_soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, PARSER)


def strip_heavy_tags(soup: Any) -> Any:
    for tag in soup(list(HEAVY_TAGS)):
        tag.decompose()
    return soup
