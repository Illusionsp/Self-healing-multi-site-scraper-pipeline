from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

try:  # Pydantic v2 is used when installed; the fallback keeps the repo runnable offline.
    from pydantic import BaseModel, Field, ValidationError as PydanticValidationError, field_validator

    _HAS_PYDANTIC = True
except ImportError:  # pragma: no cover - exercised only in minimal environments
    _HAS_PYDANTIC = False


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


if _HAS_PYDANTIC:
    ValidationError = PydanticValidationError

    class ProductRecord(BaseModel):
        title: str = Field(..., min_length=1)
        price: float = Field(..., ge=0)
        currency: str = Field(..., min_length=1, max_length=8)
        availability: str = Field(..., min_length=1)
        url: str
        category: str = Field(..., min_length=1)
        scraped_at: datetime = Field(default_factory=utcnow)

        @field_validator("currency")
        @classmethod
        def normalize_currency(cls, v: str) -> str:
            return (v or "").strip().upper()

        @field_validator("title", "availability", "category")
        @classmethod
        def strip_nonempty(cls, v: str) -> str:
            v = (v or "").strip()
            if not v:
                raise ValueError("Field cannot be empty")
            return v

    class HealEvent(BaseModel):
        site_id: str
        url: str
        tier: int
        reason: str
        selector_version_used: Optional[str] = None
        timestamp: datetime = Field(default_factory=utcnow)
        success: bool = False
        notes: str = ""

else:  # pragma: no cover - fallback used in this sandbox

    class ValidationError(ValueError):
        pass

    @dataclass
    class ProductRecord:
        title: str
        price: float
        currency: str
        availability: str
        url: str
        category: str
        scraped_at: datetime = field(default_factory=utcnow)

        def __post_init__(self) -> None:
            self.title = (self.title or "").strip()
            if not self.title:
                raise ValidationError("title cannot be empty")
            try:
                self.price = float(self.price)
            except Exception as e:
                raise ValidationError("price must be a number") from e
            if self.price < 0:
                raise ValidationError("price must be >= 0")
            self.currency = (self.currency or "").strip().upper()
            if not self.currency or len(self.currency) > 8:
                raise ValidationError("currency invalid")
            self.availability = (self.availability or "").strip()
            if not self.availability:
                raise ValidationError("availability cannot be empty")
            self.category = (self.category or "").strip()
            if not self.category:
                raise ValidationError("category cannot be empty")
            if not self.url:
                raise ValidationError("url cannot be empty")

    @dataclass
    class HealEvent:
        site_id: str
        url: str
        tier: int
        reason: str
        selector_version_used: Optional[str] = None
        timestamp: datetime = field(default_factory=utcnow)
        success: bool = False
        notes: str = ""


SCHEMA_BACKEND = "pydantic" if _HAS_PYDANTIC else "dataclass-fallback"
