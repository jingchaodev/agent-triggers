"""ISO 8601 duration subset (days, hours, minutes, seconds) -> timedelta."""
from __future__ import annotations
import re
from datetime import timedelta

_RE = re.compile(r"^P(?:(?P<d>\d+)D)?(?:T(?:(?P<h>\d+)H)?(?:(?P<m>\d+)M)?(?:(?P<s>\d+)S)?)?$")


def parse_duration(text: str) -> timedelta:
    m = _RE.match(text)
    if not m or text in ("P", "PT"):
        raise ValueError(f"bad duration {text!r}")
    return timedelta(days=int(m["d"] or 0), hours=int(m["h"] or 0), minutes=int(m["m"] or 0), seconds=int(m["s"] or 0))
