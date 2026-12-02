"""Adapters for pages that offer no feed: list id diff and content hash.

Both take an injected `get_text` (a file read in tests, an HTTP GET in a Consumer), so neither touches the
network. Both are baseline-first: the first successful run records state and emits nothing, so enabling a
trigger never floods the owner with everything already on the page.

Each fails LOUDLY (SourceError, nothing committed) when the page no longer looks like it did, because
"the page redesign removed every row" must never be mistaken for "every listing was removed" or
"the content changed".
"""
from __future__ import annotations
import hashlib
import html
import json
import re
from .items import Item
from .sources import SourceError, json_array

_SCRIPT_STYLE = re.compile(r"(?is)<(script|style)\b.*?</\1\s*>")
_TAGS = re.compile(r"(?s)<[^>]+>")
_WS = re.compile(r"\s+")


class ListDiffSource:
    """New ids on a list page. Cursor: JSON list of ids ever seen (capped at observe.max_ids)."""

    def __init__(self, get_text, observe: dict, account: str, observed_at: str):
        self.account = account
        self._get_text = get_text
        self._obs = observe
        self._json = observe.get("format", "regex") == "json"
        if self._json:
            self._id_group = observe["id_field"]
        else:
            self._rx = re.compile(observe["item_regex"])
            self._id_group = observe.get("id_group", "id")
            if self._id_group not in self._rx.groupindex:
                raise ValueError(f"id_group {self._id_group!r} is not a named group of item_regex")
        self._baseline = observe.get("baseline_first_run", True)
        self._max = int(observe.get("max_ids", 1000))
        self._at = observed_at

    def fetch(self, cursor: str | None):
        rows: dict[str, Item] = {}
        if self._json:
            for row in json_array(self._get_text(), self._obs.get("array_path")):
                if not isinstance(row, dict) or self._id_group not in row:
                    raise SourceError(f"list element without id field {self._id_group!r}")
                rid = str(row[self._id_group])
                rows.setdefault(rid, Item(id=rid, time=self._at, fields=row))
        else:
            for m in self._rx.finditer(self._get_text()):
                fields = {k: (v if v is not None else "") for k, v in m.groupdict().items()}
                rid = fields[self._id_group]
                rows.setdefault(rid, Item(id=rid, time=self._at, fields=fields))
            if not rows:
                raise SourceError("list page matched no rows (page layout may have changed; item_regex needs repair)")
        seen = json.loads(cursor) if cursor else []
        new = [it for rid, it in rows.items() if rid not in set(seen)]
        merged = (seen + [it.id for it in new])[-self._max:]
        emit = [] if (cursor is None and self._baseline) else new
        return iter(emit), json.dumps(merged)


def normalise(text: str, observe: dict) -> str:
    region = observe.get("region_regex")
    if region:
        m = re.search(region, text)
        if not m:
            raise SourceError("content region not found (region_regex no longer matches; page layout may have changed)")
        text = m.group(1) if m.re.groups else m.group(0)
    text = _SCRIPT_STYLE.sub(" ", text)
    text = html.unescape(_TAGS.sub(" ", text))
    for pattern in observe.get("ignore", []):
        text = re.sub(pattern, " ", text)
    return _WS.sub(" ", text).strip()


def _number(text: str, spec: dict | None):
    if not spec:
        return None
    m = re.search(spec["regex"], text)
    if not m:
        return None
    try:
        return float(m.group(spec.get("group", 1)).replace(",", ""))
    except ValueError:
        return None


class ContentHashSource:
    """Change detection by normalised-content hash, with an optional extracted number.

    Cursor: JSON {"hash", "number"}. On change one Item is emitted; its id embeds the observation time so a
    flip back to an earlier version is a new event instead of a deduplicated one.
    """

    TEXT_MAX = 2000

    def __init__(self, get_text, observe: dict, account: str, observed_at: str):
        self.account = account
        self._get_text = get_text
        self._observe = observe
        self._at = observed_at

    def fetch(self, cursor: str | None):
        text = normalise(self._get_text(), self._observe)
        digest = hashlib.sha256(text.encode()).hexdigest()
        number = _number(text, self._observe.get("number"))
        state = json.dumps({"hash": digest, "number": number}, sort_keys=True)
        if cursor is None:
            return iter([]), state
        prev = json.loads(cursor)
        if prev["hash"] == digest:
            return iter([]), cursor
        fields = {"changed": True, "hash": digest, "previous_hash": prev["hash"], "text": text[: self.TEXT_MAX],
                  "number": number, "previous_number": prev.get("number")}
        if number is not None and prev.get("number") is not None:
            fields["number_delta"] = round(number - prev["number"], 4)
            if prev["number"]:
                fields["number_delta_pct"] = round((number - prev["number"]) / prev["number"] * 100, 2)
        item = Item(id=f"{digest[:12]}@{self._at}", time=self._at, fields=fields)
        return iter([item]), state
