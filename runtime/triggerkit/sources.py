"""Source adapters. The seam: parse_sample(path) -> Item (and, in the runtime, fetch(cursor))."""
from __future__ import annotations
import email
import re
from datetime import timezone
from email import policy
from email.utils import parsedate_to_datetime, parseaddr
from pathlib import Path
from .items import Item


def parse_eml(path: Path) -> Item:
    msg = email.message_from_bytes(Path(path).read_bytes(), policy=policy.default)
    name, addr = parseaddr(str(msg.get("From", "")))
    body_part = msg.get_body(preferencelist=("plain", "html"))
    body = body_part.get_content() if body_part is not None else ""
    if body_part is not None and body_part.get_content_type() == "text/html":
        body = re.sub(r"<[^>]+>", " ", body)
    mid = str(msg.get("Message-ID", "")).strip().strip("<>")
    when = parsedate_to_datetime(str(msg["Date"])).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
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


def parse_feed_item(path: Path) -> Item:
    """One RSS <item> or Atom <entry> per file. Sample files are trusted-small; see CONTRIBUTING on XML limits."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(Path(path).read_text())

    def text(*names):
        for el in root.iter():
            local = el.tag.rsplit("}", 1)[-1]
            if local in names and (el.text or "").strip():
                return el.text.strip()
        return ""

    link = text("link")
    if not link:
        for el in root.iter():
            if el.tag.rsplit("}", 1)[-1] == "link" and el.get("href"):
                link = el.get("href")
    guid = text("guid", "id") or link
    fields = {
        "title": text("title"), "link": link,
        "summary": text("description", "summary", "content"),
        "categories": [el.text.strip() for el in root.iter() if el.tag.rsplit("}", 1)[-1] == "category" and el.text],
    }
    return Item(id=guid, time=_iso(text("pubDate", "published", "updated")), fields=fields)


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
