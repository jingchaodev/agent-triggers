"""Reference runtime. Interface: Runtime(path).run_once(trigger, source, now) plus read-only inspectors.

Events, outbox rows and the Cursor are written in ONE SQLite transaction (ADR 0003). A source failure
commits nothing. An Item that cannot be evaluated is recorded in item_errors and skipped, so one poison
Item cannot block the stream.
"""
from __future__ import annotations
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from .match import evaluate
from .items import Item
from .absence import evaluate_absence
from .combine import evaluate_combination

SCHEMA = """
CREATE TABLE IF NOT EXISTS cursors(trigger_id TEXT PRIMARY KEY, cursor TEXT);
CREATE TABLE IF NOT EXISTS events(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, trigger_id TEXT NOT NULL, source TEXT NOT NULL, id TEXT NOT NULL,
  type TEXT NOT NULL, account TEXT, time TEXT NOT NULL, fields TEXT NOT NULL, raw_ref TEXT, emitted_at TEXT NOT NULL,
  UNIQUE(trigger_id, source, id));
CREATE TABLE IF NOT EXISTS outbox(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, trigger_id TEXT NOT NULL, event_id TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS item_errors(trigger_id TEXT NOT NULL, item_id TEXT NOT NULL, error TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS run_stats(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, trigger_id TEXT NOT NULL, at TEXT NOT NULL, rule_version INTEGER,
  items_seen INTEGER NOT NULL, prefilter_passed INTEGER NOT NULL, matched INTEGER NOT NULL);
"""


_PLACEHOLDER = __import__("re").compile(r"\{([A-Za-z_][A-Za-z0-9_.]*)\}")


def render_summary(template: str, fields: dict) -> str:
    """Fill {name} and {dotted.path} placeholders from fields; unknown placeholders stay as written."""
    def fill(m):
        node = fields
        for part in m.group(1).split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return m.group(0)
        return str(node)
    return _PLACEHOLDER.sub(fill, template)


@dataclass
class RunReport:
    items_seen: int = 0
    prefilter_passed: int = 0
    matched: int = 0
    emitted: int = 0
    duplicates: int = 0
    item_errors: list = field(default_factory=list)
    error: str | None = None
    exception: Exception | None = None  # the source exception behind `error`, for callers that react to its type


class Runtime:
    def __init__(self, db_path):
        self._path = Path(db_path)
        with self._connect() as c:
            c.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(self._path)
        c.row_factory = sqlite3.Row
        return c

    # ---- the one write entry point -------------------------------------------------------------
    def run_once(self, trigger: dict, source, now: str) -> RunReport:
        tid = trigger["id"]
        report = RunReport()
        cur = self.cursor(tid)
        try:
            items_iter, next_cursor = source.fetch(cur)
            items = list(items_iter)  # fully consumed BEFORE any write: a mid-stream failure commits nothing
        except Exception as exc:  # noqa: BLE001 - any source failure must be contained and reported
            report.error = f"{type(exc).__name__}: {exc}"
            report.exception = exc
            return report

        planned: list[tuple[Item, dict]] = []
        for item in items:
            report.items_seen += 1
            try:
                out = evaluate(trigger, item)
            except Exception as exc:  # noqa: BLE001
                report.item_errors.append((item.id, f"{type(exc).__name__}: {exc}"))
                continue
            if out.prefilter_passed:
                report.prefilter_passed += 1
            if out.matched:
                report.matched += 1
                planned.append((item, self._fields(trigger, item, out.extracted)))

        conn = self._connect()
        try:
            with conn:  # single transaction: events + outbox + stats + errors + cursor
                for item, fields in planned:
                    cur_ins = conn.execute(
                        "INSERT OR IGNORE INTO events(trigger_id,source,id,type,account,time,fields,raw_ref,emitted_at) VALUES(?,?,?,?,?,?,?,?,?)",
                        (tid, trigger["source"], item.id, trigger["event"]["type"], getattr(source, "account", None),
                         item.time, json.dumps(fields, sort_keys=True), item.raw_ref, now))
                    if cur_ins.rowcount:
                        report.emitted += 1
                        conn.execute("INSERT INTO outbox(trigger_id,event_id,created_at) VALUES(?,?,?)", (tid, item.id, now))
                    else:
                        report.duplicates += 1
                for item_id, err in report.item_errors:
                    conn.execute("INSERT INTO item_errors VALUES(?,?,?,?)", (tid, item_id, err, now))
                conn.execute("INSERT INTO run_stats(trigger_id,at,rule_version,items_seen,prefilter_passed,matched) VALUES(?,?,?,?,?,?)",
                             (tid, now, trigger.get("match", {}).get("version"), report.items_seen, report.prefilter_passed, report.matched))
                conn.execute("INSERT INTO cursors(trigger_id,cursor) VALUES(?,?) ON CONFLICT(trigger_id) DO UPDATE SET cursor=excluded.cursor",
                             (tid, next_cursor))
        finally:
            conn.close()
        return report

    def run_derived(self, trigger: dict, now: str) -> RunReport:
        """Evaluate an absence or combination trigger over Events that OTHER triggers emitted.

        Idempotent: derived Events have deterministic ids and the (trigger, source, id) key dedupes them.
        A heartbeat's start time is the cursor, recorded at its first run.
        """
        method = trigger["observe"]["method"]
        if method not in ("absence", "combination"):
            raise ValueError(f"run_derived needs an absence or combination trigger, got {method!r}")
        tid = trigger["id"]
        report = RunReport()
        with self._connect() as c:
            rows = c.execute("SELECT * FROM events WHERE trigger_id<>? ORDER BY seq", (tid,)).fetchall()
        events = [{"source": r["source"], "account": r["account"], "type": r["type"], "id": r["id"], "time": r["time"],
                   "fields": json.loads(r["fields"]), "raw_ref": r["raw_ref"]} for r in rows]
        since = self.cursor(tid)
        if method == "absence":
            derived = evaluate_absence(trigger, events, now, since=since or now)
        else:
            derived = evaluate_combination(trigger, events, now)
        conn = self._connect()
        try:
            with conn:
                for ev in derived:
                    fields = dict(ev["fields"])
                    fields["summary"] = render_summary(trigger["event"]["summary"], fields)
                    ins = conn.execute(
                        "INSERT OR IGNORE INTO events(trigger_id,source,id,type,account,time,fields,raw_ref,emitted_at) VALUES(?,?,?,?,?,?,?,?,?)",
                        (tid, ev["source"], ev["id"], ev["type"], ev["account"], ev["time"],
                         json.dumps(fields, sort_keys=True), ev["raw_ref"], now))
                    report.items_seen += 1
                    if ins.rowcount:
                        report.emitted += 1
                        conn.execute("INSERT INTO outbox(trigger_id,event_id,created_at) VALUES(?,?,?)", (tid, ev["id"], now))
                    else:
                        report.duplicates += 1
                if since is None:
                    conn.execute("INSERT INTO cursors(trigger_id,cursor) VALUES(?,?)", (tid, now))
        finally:
            conn.close()
        return report

    @staticmethod
    def _fields(trigger: dict, item: Item, extracted: dict) -> dict:
        fields = dict(extracted)
        for name in trigger["event"].get("fields", []):
            if name in item.fields:
                fields[name] = item.fields[name]
        fields["summary"] = render_summary(trigger["event"]["summary"], {**item.fields, **extracted})
        return fields

    # ---- inspection / maintenance --------------------------------------------------------------
    def cursor(self, trigger_id: str) -> str | None:
        with self._connect() as c:
            row = c.execute("SELECT cursor FROM cursors WHERE trigger_id=?", (trigger_id,)).fetchone()
        return row["cursor"] if row else None

    def reset_cursor(self, trigger_id: str) -> None:
        with self._connect() as c:
            c.execute("DELETE FROM cursors WHERE trigger_id=?", (trigger_id,))

    def events(self, trigger_id: str) -> list[dict]:
        with self._connect() as c:
            rows = c.execute("SELECT * FROM events WHERE trigger_id=? ORDER BY seq", (trigger_id,)).fetchall()
        return [{"source": r["source"], "account": r["account"], "type": r["type"], "id": r["id"],
                 "time": r["time"], "fields": json.loads(r["fields"]), "raw_ref": r["raw_ref"]} for r in rows]

    def outbox(self, trigger_id: str, status: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM outbox WHERE trigger_id=?", [trigger_id]
        if status:
            q += " AND status=?"
            args.append(status)
        with self._connect() as c:
            return [dict(r) for r in c.execute(q + " ORDER BY seq", args).fetchall()]

    def window_stats(self, trigger_id: str, last_n_runs: int = 10) -> list[dict]:
        with self._connect() as c:
            rows = c.execute("SELECT * FROM run_stats WHERE trigger_id=? ORDER BY seq DESC LIMIT ?", (trigger_id, last_n_runs)).fetchall()
        return [dict(r) for r in reversed(rows)]
