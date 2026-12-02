"""A small scheduler: poll each Trigger instance on its own interval, run derived Triggers, keep state in SQLite.

  - due times, adaptive back-off after empty runs, exponential back-off after failures, and polite deferrals are all
    persisted (`scheduler_state`), so a restart neither runs early nor forgets a back-off
  - source Triggers run before derived ones in a tick, so a derived Trigger sees the Events produced a moment earlier
  - a failing source never stops the loop; the error is recorded and retried with back-off
  - stopping (an Event, wired to SIGINT/SIGTERM by the CLI) finishes the instance that is running and returns

Config (YAML):  db: state.sqlite
                instances:
                  - trigger: triggers/github/github-advisory-critical-published.yaml     # web triggers poll live by default
                  - trigger: triggers/email/billing-payment-failed.yaml
                    source: {type: gmail, query: "category:updates", initial_after: P2D}   # or mbox / eml (path) 
                  - trigger: triggers/derived/backup-success-missing.yaml
"""
from __future__ import annotations
import json
import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import yaml
from . import spec as specmod
from .durations import parse_duration
from .http import PoliteDeferral
from .schedule import next_delay

SCHEMA = """
CREATE TABLE IF NOT EXISTS scheduler_state(
  instance TEXT PRIMARY KEY, next_due REAL NOT NULL, empty_streak INTEGER NOT NULL DEFAULT 0,
  failure_streak INTEGER NOT NULL DEFAULT 0, last_run REAL, last_status TEXT, last_error TEXT);
"""
SOURCE_TYPES = ("live", "file", "eml", "mbox", "gmail")
DEFAULT_SCHEDULE = {"interval": "PT1H", "jitter": 0.2, "backoff_factor": 2, "max_interval": "PT6H"}
WEB_METHODS = ("feed_item", "json_item", "list_diff", "content_hash")


@dataclass
class Instance:
    id: str
    trigger: dict
    params: dict = field(default_factory=dict)
    source: dict | None = None
    account: str = "local"

    @property
    def derived(self) -> bool:
        return self.trigger["observe"]["method"] in ("absence", "combination")


@dataclass
class Config:
    db: Path
    instances: list[Instance]


def load_config(path) -> Config:
    path = Path(path)
    raw = yaml.safe_load(path.read_text()) or {}
    base = path.parent
    rel = lambda p: str((base / p) if not Path(p).is_absolute() else Path(p))  # noqa: E731
    instances, seen = [], set()
    for entry in raw.get("instances") or []:
        trig = specmod.load_yaml(Path(rel(entry["trigger"])))
        iid = entry.get("id") or trig["id"]
        if iid in seen:
            raise ValueError(f"duplicate instance id {iid!r}")
        seen.add(iid)
        source = entry.get("source")
        method = trig["observe"]["method"]
        if source:
            if source.get("type") not in SOURCE_TYPES:
                raise ValueError(f"instance {iid!r}: unknown source type {source.get('type')!r} (use one of {', '.join(SOURCE_TYPES)})")
            source = dict(source)
            if "path" in source:
                source["path"] = rel(source["path"])
        elif method == "email_message":
            raise ValueError(f"instance {iid!r}: an email trigger needs a source (gmail, mbox or eml)")
        instances.append(Instance(iid, trig, entry.get("params") or {}, source, entry.get("account", "local")))
    if not instances:
        raise ValueError("config has no instances")
    return Config(db=Path(rel(raw.get("db", "triggerkit.sqlite"))), instances=instances)


def default_source_factory(fetcher, gmail_client_factory=None):
    """Returns factory(instance, now_iso) -> Source for a config instance."""
    from .live import live_source
    from .snapshot_sources import ContentHashSource, ListDiffSource
    from .sources import EmlFolderSource, FeedFileSource, JsonListSource, MboxSource

    def factory(inst: Instance, now_iso: str):
        trig, src = inst.trigger, inst.source or {"type": "live"}
        kind, method = src["type"], trig["observe"]["method"]
        if kind == "live":
            return live_source(trig, fetcher, inst.account, now_iso, inst.params)
        if kind == "eml":
            return EmlFolderSource(Path(src["path"]), inst.account)
        if kind == "mbox":
            return MboxSource(Path(src["path"]), inst.account)
        if kind == "file":
            path, obs = Path(src["path"]), trig["observe"]
            read = lambda: path.read_text()  # noqa: E731
            if method == "feed_item":
                return FeedFileSource(path, inst.account, now_iso, baseline_first_run=obs.get("baseline_first_run", False))
            if method == "json_item":
                return JsonListSource(read, obs, inst.account, now_iso)
            if method in ("list_diff", "content_hash"):
                return (ListDiffSource if method == "list_diff" else ContentHashSource)(read, obs, inst.account, now_iso)
            raise ValueError(f"source type 'file' cannot feed observation method {method!r}")
        if kind == "gmail":
            from .gmail import GmailSource
            client = (gmail_client_factory or _default_gmail_client)()
            return GmailSource(client, inst.account, now_iso, query=src.get("query", ""), initial_after=src.get("initial_after", "P2D"),
                               label_id=src.get("label_id", "INBOX"), max_messages=int(src.get("max_messages", 500)))
        raise ValueError(f"unknown source type {kind!r}")
    return factory


def _default_gmail_client():
    from .gmail import GmailClient, GmailCredentials, GmailTokenProvider
    return GmailClient(GmailTokenProvider(GmailCredentials.load()))


class Scheduler:
    def __init__(self, runtime, instances: list[Instance], source_factory, clock=time.time, rng=None, emit=lambda event: None):
        self.rt, self._src, self._clock, self._rng, self._emit = runtime, source_factory, clock, rng or random.Random(), emit
        self.instances = [i for i in instances if not i.derived] + [i for i in instances if i.derived]  # sources first
        with self.rt._connect() as c:
            c.executescript(SCHEMA)

    # ------------------------------------------------------------------ state
    def _state(self, iid: str):
        with self.rt._connect() as c:
            r = c.execute("SELECT * FROM scheduler_state WHERE instance=?", (iid,)).fetchone()
        return dict(r) if r else None

    def _save(self, iid, next_due, empty, fails, status, error, now):
        with self.rt._connect() as c:
            c.execute("INSERT OR REPLACE INTO scheduler_state VALUES(?,?,?,?,?,?,?)", (iid, next_due, empty, fails, now, status, error))

    def next_due_in(self) -> float | None:
        dues = [(self._state(i.id) or {"next_due": self._clock()})["next_due"] for i in self.instances]
        return max(0.0, min(dues) - self._clock()) if dues else None

    # ------------------------------------------------------------------ one pass
    def tick(self, stop=None) -> list[dict]:
        results = []
        for inst in self.instances:
            if stop is not None and stop.is_set():
                break
            st = self._state(inst.id)
            if st and st["next_due"] > self._clock():
                continue
            results.append(self._run(inst, st))
        return results

    def _run(self, inst: Instance, st: dict | None) -> dict:
        now = self._clock()
        now_iso = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        trig, tid = inst.trigger, inst.trigger["id"]
        empty, fails = (st["empty_streak"], st["failure_streak"]) if st else (0, 0)
        before = len(self.rt.events(tid))
        sched = {**DEFAULT_SCHEDULE, **(trig.get("schedule") or {})}
        polite = (trig.get("polite") or {}).get("min_interval")
        result = {"instance": inst.id, "emitted": 0, "error": None, "deferred": None}
        try:
            if inst.derived:
                rep = self.rt.run_derived(trig, now=now_iso)
            else:
                rep = self.rt.run_once(trig, self._src(inst, now_iso), now=now_iso)
            error = rep.error
            if isinstance(rep.exception, PoliteDeferral):  # not a failure: the host asked us to wait
                raise rep.exception
        except PoliteDeferral as d:
            result["deferred"] = d.retry_after
            self._save(inst.id, now + d.retry_after, empty, fails, "deferred", str(d), now)
            return result
        except Exception as exc:  # noqa: BLE001 - the loop must survive any one instance
            error = f"{type(exc).__name__}: {exc}"
            rep = None
        if error:
            fails += 1
            delay = next_delay({**sched, "backoff_factor": max(2, sched.get("backoff_factor", 2))}, fails, self._rng, polite)
            result["error"] = error
            self._save(inst.id, now + delay, empty, fails, "error", error, now)
            return result
        new = self.rt.events(tid)[before:]
        for ev in new:
            self._emit(ev)
        result["emitted"] = len(new)
        empty = 0 if new else empty + 1
        delay = next_delay(sched, empty, self._rng, polite)
        self._save(inst.id, now + delay, empty, 0, "ok", None, now)
        return result

    # ------------------------------------------------------------------ loop
    def run_forever(self, stop, wait=None, max_sleep: float = 30.0, log=lambda msg: None) -> None:
        wait = wait or stop.wait
        while not stop.is_set():
            for r in self.tick(stop):
                status = f"error: {r['error']}" if r["error"] else (f"deferred {r['deferred']:.0f}s" if r["deferred"] else f"ok emitted={r['emitted']}")
                log(f"{r['instance']}: {status}")
            if stop.is_set():
                break
            wait(min(self.next_due_in() or max_sleep, max_sleep))
