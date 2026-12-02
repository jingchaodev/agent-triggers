"""The Item: one normalised observation. Produced by Source adapters, consumed by match."""
from __future__ import annotations
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Item:
    id: str
    time: str  # ISO 8601 UTC
    fields: dict = field(default_factory=dict)
    raw_ref: str | None = None  # where to find the original (file name, URL, message id)
