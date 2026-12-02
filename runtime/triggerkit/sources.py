"""Source adapters. The seam: parse_sample(path) -> Item (and, in the runtime, fetch(cursor))."""
from __future__ import annotations
import email
import re
from datetime import timezone
from email import policy
from email.utils import parsedate_to_datetime, parseaddr
from pathlib import Path
from .items import Item


def parse_eml_bytes(data: bytes, fallback_time: str | None = None, fallback_id: str | None = None) -> Item:
    """RFC 822 message bytes -> the email Item shape. Missing Date or Message-ID use the fallbacks (else raise)."""
    msg = email.message_from_bytes(data, policy=policy.default)
    name, addr = parseaddr(str(msg.get("From", "")))
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = body_part.get_content() if body_part is not None else ""
    if body_part is not None and body_part.get_content_type() == "text/html":
        body = re.sub(r"<[^>]+>", " ", body)
    mid = str(msg.get("Message-ID", "")).strip().strip("<>") or fallback_id
    if not mid:
        raise ValueError("message has no Message-ID")
    if msg.get("Date"):
        when = parsedate_to_datetime(str(msg["Date"])).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    elif fallback_time:
        when = fallback_time
    else:
        raise ValueError("message has no Date")
    fields = {
        "from": str(msg.get("From", "")),
        "from_addr": addr.lower(),
        "from_domain": addr.lower().rsplit("@", 1)[-1] if "@" in addr else "",
        "to": str(msg.get("To", "")),
        "subject": str(msg.get("Subject", "")),
        "message_id": mid,
        "list_id": str(msg.get("List-Id", "")),
        "has_list_unsubscribe": "List-Unsubscribe" in msg,
        "in_reply_to": str(msg.get("In-Reply-To", "")),
        "body": body.strip(),
    }
    return Item(id=mid, time=when, fields=fields)


def parse_eml(path: Path) -> Item:
    return parse_eml_bytes(Path(path).read_bytes())


def _iso(value: str) -> str:
    """Normalise an RFC 822 or ISO 8601 timestamp to UTC 'YYYY-MM-DDTHH:MM:SSZ'."""
    from datetime import datetime
    value = (value or "").strip()
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class SourceError(Exception):
    """A Source could not be read or no longer looks as expected. The runtime commits nothing."""


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _entry_fields(entry, fallback_time: str) -> Item:
    kids = list(entry)

    def text(*names):  # first name in priority order that has text
        for name in names:
            for el in kids:
                if _local(el.tag) == name and (el.text or "").strip():
                    return el.text.strip()
        return ""

    link = text("link")
    if not link:
        for el in kids:
            if _local(el.tag) == "link" and el.get("href") and el.get("rel", "alternate") == "alternate":
                link = el.get("href")
                break
    guid = text("guid", "id") or link
    stamp = text("pubDate", "published", "date", "updated")
    fields = {
        "title": text("title"), "link": link,
        "summary": text("description", "summary", "content"),
        "categories": [(el.get("term") or el.text or "").strip() for el in kids
                       if _local(el.tag) == "category" and (el.get("term") or (el.text or "").strip())],
    }
    return Item(id=guid, time=_iso(stamp) if stamp else fallback_time, fields=fields)


def parse_feed(text: str, fallback_time: str) -> list[Item]:
    """Parse a whole RSS 2.0 or Atom feed (or a single <item>/<entry>) into Items.

    DOCTYPE and entity declarations are refused (entity-expansion attacks); feeds do not need them.
    """
    import xml.etree.ElementTree as ET
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise SourceError("feed rejected: DOCTYPE/ENTITY declarations are not allowed")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise SourceError(f"feed is not well-formed XML: {exc}") from exc
    entries = [root] if _local(root.tag) in ("item", "entry") else [e for e in root.iter() if _local(e.tag) in ("item", "entry")]
    if not entries:
        raise SourceError("feed contains no <item> or <entry> elements")
    return [_entry_fields(e, fallback_time) for e in entries]


def parse_feed_item(path: Path) -> Item:
    """Sample helper: first entry of a file (single item or whole feed)."""
    return parse_feed(Path(path).read_text(), fallback_time="1970-01-01T00:00:00Z")[0]


class _CursorSource:
    """Shared fetch(cursor) for adapters that list Items with (time, id) ordering; cursor is '<time>|<id>'."""

    def __init__(self, account: str):
        self.account = account

    def _all_items(self) -> list[Item]:
        raise NotImplementedError

    def fetch(self, cursor: str | None):
        items = sorted(self._all_items(), key=lambda i: (i.time, i.id))
        if cursor is not None:
            seen = tuple(cursor.split("|", 1))
            items = [i for i in items if (i.time, i.id) > seen]
        return iter(items), (f"{items[-1].time}|{items[-1].id}" if items else cursor)


class JsonListSource(_CursorSource):
    """json_item adapter: each element of a JSON list (the root, or `array_path`) is an Item; fields are its own keys.
    `get_text` is injected, so the adapter never touches the network."""

    def __init__(self, get_text, observe: dict, account: str, observed_at: str):
        super().__init__(account)
        self._get_text, self._obs, self._at = get_text, observe, observed_at

    def _all_items(self) -> list[Item]:
        out = []
        for row in json_array(self._get_text(), self._obs.get("array_path")):
            if not isinstance(row, dict) or self._obs["id_field"] not in row:
                raise SourceError(f"list element without id field {self._obs['id_field']!r}")
            out.append(Item(id=str(row[self._obs["id_field"]]), time=json_time(row.get(self._obs["time_field"]), self._at), fields=row))
        return out


class FeedSource(_CursorSource):
    """RSS/Atom adapter. `get_text` is injected (a file read in tests, an HTTP GET in a Consumer), so the
    adapter itself never touches the network."""

    def __init__(self, get_text, account: str, observed_at: str, baseline_first_run: bool = False):
        super().__init__(account)
        self._get_text = get_text
        self._observed_at = observed_at
        self._baseline = baseline_first_run

    def fetch(self, cursor):
        items, nxt = super().fetch(cursor)
        return (iter([]), nxt) if (cursor is None and self._baseline) else (items, nxt)

    def _all_items(self) -> list[Item]:
        return parse_feed(self._get_text(), fallback_time=self._observed_at)


class FeedFileSource(FeedSource):
    def __init__(self, path: Path, account: str, observed_at: str, baseline_first_run: bool = False):
        super().__init__(lambda: Path(path).read_text(), account, observed_at, baseline_first_run)


def json_time(value, fallback: str) -> str:
    """ISO strings and epoch seconds/milliseconds to UTC ISO; null or empty to `fallback`."""
    if value in (None, ""):
        return fallback
    if isinstance(value, (int, float)):
        from datetime import datetime
        secs = value / 1000 if value > 1e11 else value
        return datetime.fromtimestamp(secs, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return _iso(str(value))


def json_array(text: str, array_path: str | None):
    """The list inside a JSON document: the root, or the value at a dotted path."""
    import json
    try:
        node = json.loads(text)
    except ValueError as exc:
        raise SourceError(f"response is not JSON: {exc}") from exc
    for part in (array_path or "").split(".") if array_path else []:
        node = node.get(part) if isinstance(node, dict) else None
    if not isinstance(node, list):
        raise SourceError(f"expected a JSON list{' at ' + repr(array_path) if array_path else ''}, found {type(node).__name__}")
    return node


def parse_json_item(path: Path, id_field: str, time_field: str) -> Item:
    import json
    data = json.loads(Path(path).read_text())
    return Item(id=str(data[id_field]), time=_iso(str(data[time_field])), fields=data)


def parse_sample(spec: dict, path: Path) -> Item:
    method = spec["observe"]["method"]
    if method == "email_message":
        return parse_eml(path)
    if method == "feed_item":
        return parse_feed_item(path)
    if method == "json_item":
        return parse_json_item(path, spec["observe"]["id_field"], spec["observe"]["time_field"])
    raise ValueError(f"no sample parser for observation method {method!r}")


class EmlFolderSource:
    """Source adapter over a local folder of .eml files (stand-in for a mailbox; no network).

    fetch(cursor) -> (items, next_cursor). Cursor is "<time>|<id>" of the newest Item already seen;
    Items are returned oldest first. Contract shared by every adapter: next_cursor describes the
    position after all returned items have been consumed.
    """

    def __init__(self, folder: Path, account: str):
        self.folder = Path(folder)
        self.account = account

    def fetch(self, cursor: str | None):
        items = []
        for f in sorted(self.folder.rglob("*.eml")):
            it = parse_eml(f)
            items.append(Item(it.id, it.time, it.fields, raw_ref=f.relative_to(self.folder).as_posix()))
        items.sort(key=lambda i: (i.time, i.id))
        if cursor is not None:
            seen = tuple(cursor.split("|", 1))
            items = [i for i in items if (i.time, i.id) > seen]
        return iter(items), (f"{items[-1].time}|{items[-1].id}" if items else cursor)


class MboxSource(_CursorSource):
    """Source adapter over a local mbox file (for example a Thunderbird or Takeout export). Read-only, no network.
    Messages without a Message-ID or Date are skipped."""

    def __init__(self, path: Path, account: str):
        super().__init__(account)
        self.path = Path(path)

    def _all_items(self) -> list[Item]:
        import mailbox
        out = []
        box = mailbox.mbox(str(self.path), create=False)
        try:
            for n, msg in enumerate(box):
                try:
                    it = parse_eml_bytes(msg.as_bytes())
                except (ValueError, TypeError):
                    continue
                out.append(Item(it.id, it.time, it.fields, raw_ref=f"mbox:{n}"))
        finally:
            box.close()
        return out
