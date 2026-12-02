"""Turn one Sample file into the Items the observation method would produce from it.

  email_message  .eml                    one Item
  json_item      .json                   one Item
  feed_item      RSS/Atom file           one Item per entry (a Sample may hold several entries)
  list_diff      .snap                   the rows that are new in `current` relative to `previous`
  content_hash   .snap                   the change Item between `previous` and `current` (none if unchanged)

A .snap file is two page bodies:  `--- previous ---` ... `--- current ---` ...
Absence and combination Samples are JSON timelines and are evaluated by the tester, not here.
"""
from __future__ import annotations
import re
from pathlib import Path
from .items import Item
from .snapshot_sources import ContentHashSource, ListDiffSource
from .sources import parse_feed, parse_sample

SNAP_AT = ("2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z")
_SPLIT = re.compile(r"^--- (previous|current) ---\s*$", re.M)


def read_snapshots(path: Path) -> tuple[str, str]:
    text = Path(path).read_text()
    parts = _SPLIT.split(text)
    # ['', 'previous', body, 'current', body]
    if len(parts) != 5 or parts[1] != "previous" or parts[3] != "current":
        raise ValueError("snapshot sample needs a '--- previous ---' section followed by a '--- current ---' section")
    return parts[2].strip("\n"), parts[4].strip("\n")


def sample_items(spec: dict, path: Path) -> list[Item]:
    obs = spec["observe"]
    method = obs["method"]
    if method == "feed_item":
        return parse_feed(Path(path).read_text(), fallback_time=SNAP_AT[0])
    if method in ("list_diff", "content_hash"):
        prev, cur = read_snapshots(path)
        cls = ListDiffSource if method == "list_diff" else ContentHashSource
        _, cursor = cls(lambda: prev, obs, account="sample", observed_at=SNAP_AT[0]).fetch(None)
        items, _ = cls(lambda: cur, obs, account="sample", observed_at=SNAP_AT[1]).fetch(cursor)
        return list(items)
    return [parse_sample(spec, path)]
