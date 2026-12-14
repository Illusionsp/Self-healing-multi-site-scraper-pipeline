from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from core.html_utils import make_soup, strip_heavy_tags


@dataclass
class FingerprintResult:
    fingerprint: str
    details: Dict[str, int]


def compute_structural_fingerprint(html: str) -> FingerprintResult:
    soup = strip_heavy_tags(make_soup(html))
    tag_counts: Dict[str, int] = {}
    top_classes: List[str] = []
    semantic_ids: List[str] = []
    for el in soup.find_all(True):
        name = el.name or "unknown"
        tag_counts[name] = tag_counts.get(name, 0) + 1
        if el.parent and el.parent.name in ("body", "main", "div", "section", "article"):
            cls = " ".join(sorted(el.get("class", [])[:3]))
            if cls:
                top_classes.append(f"{name}.{cls}")
        eid = el.get("id")
        if eid and any(k in eid.lower() for k in ("price", "title", "product", "main", "content", "avail")):
            semantic_ids.append(eid)
    top_classes = sorted(set(top_classes))[:60]
    semantic_ids = sorted(set(semantic_ids))[:60]
    payload = {
        "tag_counts": dict(sorted(tag_counts.items())),
        "top_classes": top_classes,
        "semantic_ids": semantic_ids,
    }
    raw = json.dumps(payload, sort_keys=True)
    fp = hashlib.md5(raw.encode("utf-8")).hexdigest()
    details = {"tag_types": len(tag_counts), "top_classes": len(top_classes), "semantic_ids": len(semantic_ids)}
    return FingerprintResult(fingerprint=fp, details=details)


class DOMMonitor:
    def __init__(self, fingerprints_path: Path) -> None:
        self.fingerprints_path = fingerprints_path
        self._data: Dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        if self.fingerprints_path.exists():
            try:
                self._data = json.loads(self.fingerprints_path.read_text(encoding="utf-8"))
            except Exception:
                self._data = {}
        else:
            self._data = {}

    def save(self) -> None:
        self.fingerprints_path.parent.mkdir(parents=True, exist_ok=True)
        self.fingerprints_path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")

    def get_baseline(self, key: str) -> str | None:
        return self._data.get(key)

    def set_baseline(self, key: str, fingerprint: str) -> None:
        self._data[key] = fingerprint

    def check(self, key: str, html: str) -> Tuple[bool, str, str | None]:
        res = compute_structural_fingerprint(html)
        baseline = self.get_baseline(key)
        if baseline is None:
            self.set_baseline(key, res.fingerprint)
            self.save()
            return False, res.fingerprint, None
        drifted = baseline != res.fingerprint
        if drifted:
            # update baseline to new structure after detection event (caller decides), but store for visibility
            pass
        return drifted, res.fingerprint, baseline